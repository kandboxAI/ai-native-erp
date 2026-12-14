<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import dayjs from "dayjs";
import { type FormInstance } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { listDormDuties, dormDutyOptions, saveDormDuty, type DormDuty, type DutyPayload } from "@plugins/edu/web/src/api/eduDormDuty";

defineOptions({ name: "StuDormitoryWeekendDuty" });
const canManage = computed(() => hasPerms("dormitory:duty:manage"));
const query = reactive({ duty_date: "", page: 1, page_size: 20 });
const rows = ref<DormDuty[]>([]), total = ref(0), loading = ref(false);
const formatTime = (value: string) => dayjs(value).format("YYYY-MM-DD HH:mm");
const columns: TableColumnList = [
  { prop: "duty_date", label: "排班日期", width: 160 },
  { label: "值班时段", minWidth: 240, slot: "period" },
  { label: "值班老师", minWidth: 180, slot: "teachers" },
  { prop: "state", label: "状态", width: 110 },
  { prop: "remark", label: "说明", minWidth: 180, showOverflowTooltip: true },
  { label: "操作", width: 100, fixed: "right", slot: "operation" }
];
let requestId = 0;
async function load() {
  const request = ++requestId; loading.value = true;
  try {
    const {data} = await listDormDuties({...query, duty_date: query.duty_date || undefined});
    if (request === requestId) { rows.value = data.items; total.value = data.total; }
  } catch (error) { if (request === requestId) message(getHttpErrorMessage(error, "排班加载失败"), {type: "error"}); }
  finally { if (request === requestId) loading.value = false; }
}
function search() { query.page = 1; void load(); }
function reset() { query.duty_date = ""; search(); }
const visible = ref(false), preparing = ref(false), saving = ref(false), editId = ref("");
const orgName = ref("");
const teacherOptions = ref<{id: string; name: string}[]>([]);
const formRef = ref<FormInstance>();
const form = reactive<DutyPayload>({org_id: "", duty_date: "", starts_at: "", ends_at: "", teacher_ids: [], is_active: true, remark: ""});
const rules = {
  duty_date: [{required: true, message: "请选择排班日期", trigger: "change"}],
  teacher_ids: [{type: "array" as const, required: true, min: 1, message: "请选择值班老师", trigger: "change"}],
  starts_at: [{required: true, message: "请选择开始时间", trigger: "change"}],
  ends_at: [{required: true, message: "请选择结束时间", trigger: "change"}]
};
function setDutyDate(value: string) {
  if (!value) return;
  form.starts_at = dayjs(value).hour(18).format("YYYY-MM-DDTHH:mm:ssZ");
  form.ends_at = dayjs(value).add(1, "day").hour(8).format("YYYY-MM-DDTHH:mm:ssZ");
}
function setStartTime(value: string) {
  if (value) form.duty_date = dayjs(value).format("YYYY-MM-DD");
}
async function open(row?: DormDuty) {
  if (preparing.value || saving.value) return;
  preparing.value = true;
  try {
    const {data} = await dormDutyOptions(row?.org_id);
    orgName.value = data.org_name; teacherOptions.value = data.teachers;
    editId.value = row?.id || "";
    const now = dayjs();
    const dutyDate = now.format("YYYY-MM-DD");
    Object.assign(form, {org_id: data.org_id, duty_date: row?.duty_date || dutyDate,
      starts_at: row?.starts_at || "", ends_at: row?.ends_at || "", teacher_ids: row?.teachers.map(t => t.id) || [],
      is_active: row?.is_active ?? true, remark: row?.remark || "", version_no: row?.version_no});
    // 保留已离任教师的排班快照，仍可停用；重新启用时后端检查当前身份。
    for (const teacher of row?.teachers || []) if (!teacherOptions.value.some(t => t.id === teacher.id)) teacherOptions.value.push(teacher);
    if (!row) setDutyDate(dutyDate);
    formRef.value?.clearValidate(); visible.value = true;
  } catch (error) { message(getHttpErrorMessage(error, "排班选项加载失败"), {type: "error"}); }
  finally { preparing.value = false; }
}
async function save() {
  if (saving.value || !await formRef.value?.validate().catch(() => false)) return;
  saving.value = true;
  try {
    await saveDormDuty({...form}, editId.value || undefined); visible.value = false;
    message("排班已保存", {type: "success"}); await load();
  } catch (error) { message(getHttpErrorMessage(error, "保存失败"), {type: "error"}); }
  finally { saving.value = false; }
}
onMounted(load);
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <PureTableBar title="查寝排班" :columns="columns" table-key="dorm-weekend-duty" @refresh="load">
        <template #buttons><ActionButton v-if="canManage" intent="create" :loading="preparing" @click="open()">新增排班</ActionButton></template>
        <template #default="{ size, dynamicColumns }">
          <el-form inline :model="query" class="erp-query-form list-filters" @submit.prevent="search">
            <el-form-item label="查寝日期"><el-date-picker v-model="query.duty_date" value-format="YYYY-MM-DD" placeholder="请选择日期" /></el-form-item>
            <el-form-item><el-button type="primary" native-type="submit" data-list-query="search" :loading="loading">查询</el-button><el-button data-list-query="reset" @click="reset">重置</el-button></el-form-item>
          </el-form>
          <div class="erp-list-panel">
            <ReListTable engine="pure" list-key="dorm-weekend-duty" :list-heading="false" :list-refresh="load" :data="rows" :columns="dynamicColumns" :size="size" :loading="loading" row-key="id" align-whole="center" show-overflow-tooltip>
              <template #period="{row}">{{ formatTime(row.starts_at) }} 至 {{ formatTime(row.ends_at) }}</template>
              <template #teachers="{row}">{{ row.teachers.map((t: {name: string}) => t.name).join('、') }}</template>
              <template #operation="{row}"><el-button v-if="canManage && row.can_manage" link type="primary" @click="open(row)">编辑</el-button><span v-else>—</span></template>
            </ReListTable>
            <ListPagination v-model:current-page="query.page" v-model:page-size="query.page_size" :total="total" :disabled="loading" @current-change="load" @size-change="search" />
          </div>
        </template>
      </PureTableBar>
      <el-dialog v-model="visible" :title="editId ? '编辑查寝排班' : '新增查寝排班'" width="min(640px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" :disabled="saving">
          <el-form-item label="学校"><el-input :model-value="orgName" disabled /></el-form-item>
          <el-form-item label="排班日期" prop="duty_date"><el-date-picker v-model="form.duty_date" value-format="YYYY-MM-DD" @change="setDutyDate" /></el-form-item>
          <el-form-item label="开始时间" prop="starts_at"><el-date-picker v-model="form.starts_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ssZ" @change="setStartTime" /></el-form-item>
          <el-form-item label="结束时间" prop="ends_at"><el-date-picker v-model="form.ends_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ssZ" /></el-form-item>
          <el-form-item label="值班老师" prop="teacher_ids"><el-select v-model="form.teacher_ids" multiple filterable :multiple-limit="10" placeholder="选择本校教师"><el-option v-for="teacher in teacherOptions" :key="teacher.id" :value="teacher.id" :label="teacher.name" /></el-select></el-form-item>
          <el-form-item label="启用"><el-switch v-model="form.is_active" /></el-form-item>
          <el-form-item label="说明"><el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" show-word-limit /></el-form-item>
          <el-alert title="值班期间可检查本校当日应查学生；结束或停用后临时权限自动失效。" type="info" :closable="false" />
          <div class="erp-form-actions"><el-button :disabled="saving" @click="visible = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></div>
        </el-form>
      </el-dialog>
    </div>
  </ReListPresentation>
</template>
