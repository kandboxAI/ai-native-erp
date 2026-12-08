<template>
  <ReListPresentation>
  <div class="daily-page hygiene-page list-page list-presentation-container">
    <PureTableBar
      title="公共区卫生"
      :columns="columns"
      table-key="student-public-hygiene-v2"
      @refresh="refresh"
    >
      <template #buttons>
        <el-button
          data-list-action="create"
          v-if="can('create')"
          type="primary"
          @click="openForm()"
          >新增</el-button
        >
        <el-button data-action="edit" v-if="can('assignment')" @click="openAssignment"
          >责任区域</el-button
        >
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入区域 / 值日生 / 报备人"
              class="w-50!"
              @keyup.enter="onSearch"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-select
              v-model="query.class_id"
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
              v-model="query.date"
              value-format="YYYY-MM-DD"
              placeholder="请选择日期"
              class="w-40!"
            />
          </el-form-item>
          <el-form-item label="区域">
            <el-select
              v-model="query.area"
              clearable
              placeholder="请选择区域"
              class="w-45!"
            >
              <el-option
                v-for="item in areaOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="巡查时段">
            <el-select
              v-model="query.slot_key"
              clearable
              placeholder="请选择时段"
              class="w-36!"
            >
              <el-option
                v-for="item in slotOptions"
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
          :list-refresh="refresh"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          :size="size"
          :data="rows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)',
          }"
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #photos="{ row }">
            <el-button
              data-action="view"
              v-if="row.photo_count && can('detail')"
              link
              type="primary"
              @click="openDetail(row)"
              >查看（{{ row.photo_count }}）</el-button
            >
            <span v-else>{{ row.photo_count || 0 }} 张</span>
          </template>
          <template #period="{ row }">
            {{ slotLabel(row.slot_key) }}
          </template>
          <template #status="{ row }">
            <el-tag
              :type="row.status === '已报备' ? 'success' : 'warning'"
              effect="plain"
            >
              {{ row.status }}
            </el-tag>
          </template>
          <template #source="{ row }">
            {{ sourceLabel(row.source) }}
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
              @click="removeRow(row)"
              >删除</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <el-dialog
      v-model="formVisible"
      :title="form.id ? '编辑卫生报备' : '新增卫生报备'"
      width="640px"
      destroy-on-close
    >
      <el-form label-width="96px">
        <el-form-item label="日期" required>
          <el-date-picker
            v-model="form.date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="巡查时段" required>
          <el-select v-model="form.slot_key" class="w-full">
            <el-option
              v-for="item in slotOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="班级" required>
          <el-select
            v-model="form.class_id"
            filterable
            class="w-full"
            @change="onClassChange"
          >
            <el-option
              v-for="item in classOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="卫生区域" required>
          <el-input
            :model-value="selectedArea || '尚未分配，请先配置责任区域'"
            readonly
          />
        </el-form-item>
        <el-form-item label="值日生">
          <el-select
            v-model="form.duty_student_id"
            clearable
            filterable
            class="w-full"
          >
            <el-option
              v-for="student in dutyOptions"
              :key="student.value"
              :label="student.label"
              :value="student.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="报备人" required>
          <el-input :model-value="reporter" readonly />
        </el-form-item>
        <el-form-item label="现场照片" required>
          <el-upload
            v-model:file-list="uploadFiles"
            action="#"
            list-type="picture-card"
            :auto-upload="false"
            multiple
            :limit="6"
            accept="image/jpeg,image/png,image/webp,image/jpg"
          >
            <span>拍照/上传</span>
          </el-upload>
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="form.remark"
            type="textarea"
            :rows="3"
            :maxlength="5000"
            placeholder="选填，如清扫情况、补拍说明"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="formVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submitForm"
          >保存</el-button
        >
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="卫生报备详情" size="520px">
      <template v-if="current">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="报备编号">{{
            current.id
          }}</el-descriptions-item>
          <el-descriptions-item label="日期">{{
            current.date
          }}</el-descriptions-item>
          <el-descriptions-item label="巡查时段">{{
            slotLabel(current.slot_key)
          }}</el-descriptions-item>
          <el-descriptions-item label="班级">{{
            current.class_name
          }}</el-descriptions-item>
          <el-descriptions-item label="卫生区域">{{
            current.area
          }}</el-descriptions-item>
          <el-descriptions-item label="值日生">{{
            current.duty_student || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="报备人">{{
            current.reporter
          }}</el-descriptions-item>
          <el-descriptions-item label="报备时间">{{
            current.reported_at
          }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag
              :type="current.status === '已报备' ? 'success' : 'warning'"
              effect="plain"
            >
              {{ current.status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="来源">{{
            sourceLabel(current.source)
          }}</el-descriptions-item>
          <el-descriptions-item label="备注">{{
            current.remark || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="现场照片">
            <div v-if="current.photos?.length" class="detail-photos">
              <el-image
                v-for="(photo, index) in current.photos"
                :key="`${current.id}-detail-${index}`"
                :src="photo.url"
                :preview-src-list="current.photos.map((item) => item.url)"
                :initial-index="index"
                fit="cover"
                preview-teleported
                class="detail-thumb"
              />
            </div>
            <span v-else>暂无</span>
          </el-descriptions-item>
        </el-descriptions>
      </template>
    </el-drawer>
    <el-dialog
      v-model="assignmentVisible"
      title="班级卫生责任区域"
      width="520px"
    >
      <el-form label-width="96px">
        <el-form-item label="班级" required
          ><el-select
            v-model="assignmentForm.class_id"
            class="w-full"
            @change="changeAssignment"
            ><el-option
              v-for="c in assignmentClasses"
              :key="c.value"
              :label="c.label"
              :value="c.value" /></el-select
        ></el-form-item>
        <el-form-item label="责任区域" required
          ><el-input
            v-model="assignmentForm.area"
            :maxlength="255"
            placeholder="如：教学楼一楼走廊"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="assignmentVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="assigning" @click="saveAssignment"
          >保存</el-button
        ></template
      >
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";
import { ElMessageBox, type UploadUserFile } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { toUploadFiles, uploadSelectedFiles } from "@plugins/edu/web/src/api/eduFile";
import {
  hygieneOptions,
  assignmentOptions,
  assignArea,
  hygieneStudents,
  listHygiene,
  getHygiene,
  saveHygiene,
  removeHygiene,
  slotLabel,
  slotOptions,
  sourceLabel,
  statusOptions,
  suggestSlot,
  todayText,
  type HygieneRecord,
  type HygieneSlotKey,
  type HygieneStatus,
  type Option
} from "@plugins/edu/web/src/api/eduHygiene";
defineOptions({ name: "StuPublicHygiene" });
const can = (action: string) => hasPerms(`hygiene:${action}`);
const rows = ref<HygieneRecord[]>([]);
const loading = ref(false),
  saving = ref(false);
const classOptions = ref<Option[]>([]);
const dutyOptions = ref<Option[]>([]);
const reporter = ref("");
const serverToday = ref(todayText());
const formVisible = ref(false),
  detailVisible = ref(false);
const current = ref<HygieneRecord | null>(null);
const uploadFiles = ref<UploadUserFile[]>([]);
const query = reactive({
  keyword: "",
  class_id: "",
  date: "",
  area: "",
  slot_key: "" as "" | HygieneSlotKey,
  status: "" as "" | HygieneStatus
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const form = reactive({
  id: "",
  class_id: "",
  date: todayText(),
  slot_key: suggestSlot(),
  duty_student_id: "",
  remark: "",
  expected_version: undefined as number | undefined
});
const selectedArea = computed(() =>
  form.id && current.value?.class_id === form.class_id
    ? current.value.area
    : classOptions.value.find(c => c.value === form.class_id)?.area || ""
);
const areaOptions = computed(() =>
  [
    ...new Set(
      [
        ...classOptions.value.map(c => c.area || ""),
        ...rows.value.map(r => r.area)
      ].filter(Boolean)
    )
  ].map(value => ({ value, label: value }))
);
const columns: TableColumnList = [
  { prop: "date", label: "日期", width: 120 },
  { label: "巡查时段", width: 110, slot: "period" },
  { prop: "class_name", label: "班级", minWidth: 160 },
  { prop: "area", label: "卫生区域", minWidth: 150 },
  { prop: "duty_student", label: "值日生", width: 100 },
  { prop: "reporter", label: "报备人", width: 90 },
  { prop: "reported_at", label: "报备时间", minWidth: 160 },
  { label: "现场照片", width: 150, slot: "photos" },
  { label: "状态", width: 100, slot: "status" },
  { label: "来源", width: 100, slot: "source" },
  { label: "操作", width: 180, fixed: "right", slot: "operation" }
];

let requestNo = 0;
async function loadOptions() {
  const res = await hygieneOptions();
  classOptions.value = res.data.classes;
  reporter.value = res.data.reporter;
  serverToday.value = res.data.today;
}
async function refresh() {
  const no = ++requestNo;
  loading.value = true;
  try {
    const res = await listHygiene({
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    if (no === requestNo) {
      rows.value = res.data.items;
      pagination.total = res.data.total;
    }
  } catch (e) {
    message(e instanceof Error ? e.message : "列表加载失败", { type: "error" });
  } finally {
    if (no === requestNo) loading.value = false;
  }
}
function onSearch() {
  pagination.currentPage = 1;
  void refresh();
}
function resetQuery() {
  Object.assign(query, {
    keyword: "",
    class_id: "",
    date: "",
    area: "",
    slot_key: "",
    status: ""
  });
  onSearch();
}
function onPageSizeChange(v: number) {
  pagination.pageSize = v;
  onSearch();
}
function onPageCurrentChange(v: number) {
  pagination.currentPage = v;
  void refresh();
}
function onClassChange() {
  form.duty_student_id = "";
}
let rosterNo = 0;
watch(
  () => [form.class_id, form.date],
  async () => {
    const no = ++rosterNo;
    dutyOptions.value = [];
    if (!form.class_id || !form.date) return;
    try {
      const res = await hygieneStudents(form.class_id, form.date);
      if (no === rosterNo) dutyOptions.value = res.data;
    } catch (e) {
      if (no === rosterNo)
        message(e instanceof Error ? e.message : "值日生加载失败", {
          type: "error"
        });
    }
  }
);
async function openForm(row?: HygieneRecord) {
  try {
    await loadOptions();
    if (row) {
      const full = (await getHygiene(row.id)).data;
      current.value = full;
      Object.assign(form, {
        id: full.id,
        class_id: full.class_id,
        date: full.date,
        slot_key: full.slot_key,
        duty_student_id: full.duty_student_id || "",
        remark: full.remark,
        expected_version: full.version
      });
      reporter.value = full.reporter;
      uploadFiles.value = toUploadFiles(full.photos);
    } else {
      if (!classOptions.value.length) {
        message("暂无可报备班级", { type: "warning" });
        return;
      }
      Object.assign(form, {
        id: "",
        class_id: query.class_id || classOptions.value[0].value,
        date: query.date || serverToday.value,
        slot_key: query.slot_key || suggestSlot(),
        duty_student_id: "",
        remark: "",
        expected_version: undefined
      });
      uploadFiles.value = [];
    }
    formVisible.value = true;
  } catch (e) {
    message(e instanceof Error ? e.message : "表单加载失败", { type: "error" });
  }
}
async function submitForm() {
  if (saving.value) return;
  const missing = [
    !form.date && "日期",
    !form.slot_key && "巡查时段",
    !form.class_id && "班级",
    !selectedArea.value && "责任区域",
    !uploadFiles.value.length && "现场照片"
  ].filter(Boolean);
  if (missing.length) {
    message(`请补齐：${missing.join("、")}`, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await saveHygiene(
      {
        class_id: form.class_id,
        date: form.date,
        slot_key: form.slot_key,
        duty_student_id: form.duty_student_id || null,
        remark: form.remark.trim(),
        photo_ids: await uploadSelectedFiles(
          uploadFiles.value,
          "hygiene_photo"
        ),
        ...(form.id ? { expected_version: form.expected_version } : {})
      },
      form.id || undefined
    );
    formVisible.value = false;
    message("已保存", { type: "success" });
    await refresh();
  } catch (e) {
    message(e instanceof Error ? e.message : "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
async function openDetail(row: HygieneRecord) {
  try {
    current.value = (await getHygiene(row.id)).data;
    detailVisible.value = true;
  } catch (e) {
    message(e instanceof Error ? e.message : "详情加载失败", { type: "error" });
  }
}
async function removeRow(row: HygieneRecord) {
  try {
    await ElMessageBox.confirm("确认删除此条卫生报备？", "提示", {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    });
    await removeHygiene(row);
    await refresh();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      message(e instanceof Error ? e.message : "删除失败", { type: "error" });
  }
}
const assignmentVisible = ref(false),
  assigning = ref(false);
const assignmentClasses = ref<Option[]>([]);
const assignmentForm = reactive({ class_id: "", area: "" });
function changeAssignment() {
  assignmentForm.area =
    assignmentClasses.value.find(c => c.value === assignmentForm.class_id)
      ?.area || "";
}
async function openAssignment() {
  try {
    assignmentClasses.value = (await assignmentOptions()).data.classes;
    assignmentForm.class_id = assignmentClasses.value[0]?.value || "";
    changeAssignment();
    assignmentVisible.value = true;
  } catch (e) {
    message(e instanceof Error ? e.message : "区域配置加载失败", {
      type: "error"
    });
  }
}
async function saveAssignment() {
  if (assigning.value) return;
  if (!assignmentForm.class_id || !assignmentForm.area.trim()) {
    message("请选择班级并填写责任区域", { type: "warning" });
    return;
  }
  assigning.value = true;
  try {
    await assignArea({
      ...assignmentForm,
      area: assignmentForm.area.trim(),
      expected_version: assignmentClasses.value.find(
        c => c.value === assignmentForm.class_id
      )?.assignment_version
    });
    assignmentVisible.value = false;
    await loadOptions();
    message("责任区域已保存，历史报备保留原区域", { type: "success" });
  } catch (e) {
    message(e instanceof Error ? e.message : "区域配置保存失败", {
      type: "error"
    });
  } finally {
    assigning.value = false;
  }
}
let reviewCreate = false;
async function openReviewCreate() {
  if (!reviewCreate) return;
  reviewCreate = false;
  if (can("create")) await openForm();
  else message("当前账号没有登记卫生报备的权限", { type: "warning" });
}
useDutyReviewSource(params => {
  Object.assign(query, { class_id: params.class_id || "", date: params.date || "", slot_key: params.slot_key || "", keyword: "", area: "", status: "" });
  pagination.currentPage = 1;
  reviewCreate = params.open_create === "1";
}, async () => { await refresh(); await openReviewCreate(); });
onMounted(async () => {
  try {
    await loadOptions();
  } catch (e) {
    message(e instanceof Error ? e.message : "选项加载失败", { type: "error" });
  }
  await refresh();
  await openReviewCreate();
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

.form-hint {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.photo-cell {
  display: flex;
  gap: 4px;
  justify-content: center;
}

.thumb,
.detail-thumb {
  width: 40px;
  height: 40px;
  border-radius: 4px;
}

.detail-photos {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.detail-thumb {
  width: 88px;
  height: 88px;
}
</style>
