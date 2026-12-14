<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
/**
 * 排考管理（需求 3 / B-3「与排课系统联动排考」）。
 *
 * 需求原文：把**考试时间段按一节课排入课表**并**自动生成成绩单**。
 * 本页的三块能力：
 * 1. 一键排考：选一次考试 + 时间窗，点一下把所有开课计划按一节课铺进去；
 * 2. 场次列表：分页查看、人工改期/改考场/改监考人、状态流转；
 * 3. 未排原因：排不下的开课计划带**可读原因**（班级撞课、教师撞课、
 *    场地被占、已存在非草稿场次……），不是干巴巴的报错。
 *
 * 口径提醒：考试**不回写常态课表**（`edu_sched_entry` 是每周固定模板），
 * 排考只占一个节次并与已发布课表做冲突校验。
 */
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  autoPlanExamSessions,
  changeExamSessionStatus,
  deleteExamSession,
  getExamSessionList,
  getExamSessionOptions,
  saveExamSession,
  type ExamSession,
  type ExamSessionOption,
  type ExamSessionStatus,
} from "@plugins/edu/web/src/api/educationScheduling";
import { hasPerms } from "@/utils/auth";

defineOptions({ name: "EduExamSchedule" });

const STATUS_TAG: Record<
  string,
  "info" | "primary" | "warning" | "success" | "danger"
> = {
  draft: "info",
  scheduled: "primary",
  in_progress: "warning",
  closed: "success",
  cancelled: "danger",
};

/** 后端状态机（exam_session_service.ALLOWED_TRANSITIONS） */
const NEXT_STATUS: Record<string, ExamSessionStatus[]> = {
  draft: ["scheduled", "cancelled"],
  scheduled: ["in_progress", "cancelled"],
  in_progress: ["closed"],
  closed: [],
  cancelled: ["draft"],
};

const loading = ref(false);
const optionsLoading = ref(false);
const optionsError = ref("");
const listError = ref("");
const saveError = ref("");
const planError = ref("");
const offerings = ref<ExamSessionOption[]>([]);
let optionsRequest = 0;
const STATUS_ACTION: Record<string, string> = {
  scheduled: "确认排定",
  in_progress: "开始考试",
  closed: "结束考试",
  cancelled: "取消这场考试",
  draft: "恢复为草稿",
};
const submitting = ref(false);

const exams = ref<ExamSessionOption[]>([]);
const timeSlots = ref<ExamSessionOption[]>([]);
const rooms = ref<ExamSessionOption[]>([]);
const teachers = ref<ExamSessionOption[]>([]);
const statusOptions = ref<{ value: string; label: string }[]>([]);

const rows = ref<ExamSession[]>([]);
const total = ref(0);

const query = reactive({
  exam_id: "",
  status_code: "",
  from_date: "",
  to_date: "",
  page: 1,
  page_size: 20,
});

const canManage = computed(() => hasPerms(["education:exam-schedule:manage"]));

const selectedExam = computed(() =>
  exams.value.find((item) => item.value === query.exam_id),
);

/* ───────── 一键排考 ───────── */
const planVisible = ref(false);
const planForm = reactive({
  exam_id: "",
  start_date: "",
  end_date: "",
  offering_ids: [] as string[],
  slot_ids: [] as string[],
  room_ids: [] as string[],
  full_score: 100,
  generate_sheets: true,
  overwrite: false,
});
const planResult = ref<{
  planned: number;
  failed: Array<{ offering_no: string; session_date: string; reason: string }>;
  summary: Record<string, any>;
} | null>(null);

/* ───────── 手工排定 ───────── */
const editVisible = ref(false);
const editForm = reactive({
  id: "",
  exam_id: "",
  offering_id: "",
  session_date: "",
  start_slot_id: "",
  consecutive_periods: 1,
  room_id: "",
  invigilator_teacher_id: "",
  full_score: 100,
  remark: "",
});

function openPlan() {
  planError.value = "";
  planResult.value = null;
  planForm.exam_id = query.exam_id || exams.value[0]?.value || "";
  const exam = exams.value.find((item) => item.value === planForm.exam_id);
  planForm.start_date = exam?.start_date || "";
  planForm.end_date = exam?.end_date || "";
  planForm.offering_ids = [];
  planForm.slot_ids = [];
  planForm.room_ids = [];
  planForm.full_score = 100;
  planForm.generate_sheets = true;
  planForm.overwrite = false;
  planVisible.value = true;
  void loadOptions(planForm.exam_id);
}

function onPlanExamChange(value: string) {
  planForm.offering_ids = [];
  planForm.slot_ids = [];
  planForm.room_ids = [];
  const exam = exams.value.find((item) => item.value === value);
  planForm.start_date = exam?.start_date || "";
  planForm.end_date = exam?.end_date || "";
  void loadOptions(value);
}

async function submitPlan() {
  planError.value = "";
  if (submitting.value) return;
  planResult.value = null;
  if (!planForm.exam_id) {
    ElMessage.warning("请选择考试");
    return;
  }
  if (
    planForm.start_date &&
    planForm.end_date &&
    planForm.end_date < planForm.start_date
  ) {
    ElMessage.warning("结束日期不能早于开始日期，请重新选择排考日期");
    return;
  }
  submitting.value = true;
  try {
    const { data } = await autoPlanExamSessions({
      schedule_source_key: "formal_calendar",
      exam_id: planForm.exam_id,
      offering_ids: planForm.offering_ids.length
        ? planForm.offering_ids
        : undefined,
      start_date: planForm.start_date || undefined,
      end_date: planForm.end_date || undefined,
      slot_ids: planForm.slot_ids.length ? planForm.slot_ids : undefined,
      room_ids: planForm.room_ids.length ? planForm.room_ids : undefined,
      full_score: Number(planForm.full_score) || 100,
      generate_sheets: planForm.generate_sheets,
      overwrite: planForm.overwrite,
    });
    planResult.value = {
      planned: data.planned,
      failed: data.failed,
      summary: data.summary as Record<string, any>,
    };
    if (data.failed.length)
      ElMessage.warning(
        `已排定 ${data.planned} 场，还有 ${data.failed.length} 场未排定，请查看下方原因`,
      );
    else ElMessage.success(`已排定 ${data.planned} 场考试`);
    await loadRows();
  } catch (error: any) {
    planError.value = getHttpErrorMessage(
      error,
      "本次排考未能完成，请核对提示后重试",
    );
    ElMessage.error(planError.value);
  } finally {
    submitting.value = false;
  }
}

/* ───────── 手工排定 / 改期 ───────── */
// el-table 的作用域插槽行类型是 DefaultRow，这里显式收 any，
// 否则模板里的 row 无法赋给 ExamSession（存量页面同样处理）。
/* eslint-disable @typescript-eslint/no-explicit-any */
function openEdit(row?: any) {
  saveError.value = "";
  editForm.id = row?.id || "";
  editForm.exam_id =
    row?.exam_id || query.exam_id || exams.value[0]?.value || "";
  editForm.offering_id = row?.offering_id || "";
  editForm.session_date = row?.session_date || "";
  editForm.start_slot_id = row?.start_slot_id || "";
  editForm.consecutive_periods = row?.consecutive_periods ?? 1;
  editForm.room_id = row?.room_id || "";
  editForm.invigilator_teacher_id = row?.invigilator_teacher_id || "";
  editForm.full_score = Number(row?.full_score ?? 100) || 100;
  editForm.remark = row?.remark || "";
  editVisible.value = true;
  void loadOptions(editForm.exam_id);
}

async function submitEdit() {
  saveError.value = "";
  if (submitting.value) return;
  if (
    !editForm.exam_id ||
    !editForm.offering_id ||
    !editForm.session_date ||
    !editForm.start_slot_id
  ) {
    ElMessage.warning("请填写考试、开课计划、日期与节次");
    return;
  }
  submitting.value = true;
  try {
    await saveExamSession({
      schedule_source_key: "formal_calendar",
      exam_id: editForm.exam_id,
      offering_id: editForm.offering_id,
      session_date: editForm.session_date,
      start_slot_id: editForm.start_slot_id,
      consecutive_periods: editForm.consecutive_periods,
      room_id: editForm.room_id || null,
      invigilator_teacher_id: editForm.invigilator_teacher_id || null,
      full_score: Number(editForm.full_score) || 100,
      remark: editForm.remark || null,
    });
    ElMessage.success("已保存");
    editVisible.value = false;
    await loadRows();
  } catch (error: any) {
    saveError.value = getHttpErrorMessage(
      error,
      "考试安排未能保存，请核对提示后重试",
    );
    ElMessage.error(saveError.value);
  } finally {
    submitting.value = false;
  }
}

async function changeStatus(row: any, status: ExamSessionStatus) {
  try {
    await ElMessageBox.confirm(
      `确定要${STATUS_ACTION[status]}吗？${status === "in_progress" ? "开始后将不能再修改时间、考场和监考教师。" : status === "closed" ? "结束后将保留记录，不能重新排考。" : "请核对所选班级、课程和考试日期。"}`,
      `${row.class_name} · ${row.course_name}`,
      {
        confirmButtonClass: ["draft", "cancelled", "closed"].includes(status)
          ? "app-button-warning"
          : "",
        type: "warning",
        confirmButtonText: "确认",
        cancelButtonText: "返回"
      },
    );
  } catch {
    return;
  }
  try {
    await changeExamSessionStatus(row.id, { status_code: status });
    ElMessage.success(
      `操作成功：${statusOptions.value.find((item) => item.value === status)?.label || STATUS_ACTION[status]}`,
    );
    await loadRows();
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "状态流转失败"));
  }
}

async function removeRow(row: any) {
  try {
    await ElMessageBox.confirm(
      `确认删除 ${row.class_name} ${row.course_name} 的这场考试安排？`,
      "删除排考",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      },
    );
  } catch {
    return;
  }
  try {
    await deleteExamSession(row.id);
    ElMessage.success("已删除");
    await loadRows();
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "删除失败"));
  }
}

function resetQuery() {
  query.exam_id = "";
  query.status_code = "";
  query.from_date = "";
  query.to_date = "";
  query.page = 1;
  loadRows();
}

function search() {
  query.page = 1;
  loadRows();
}

async function onEditExamChange(value: string) {
  editForm.offering_id = "";
  editForm.start_slot_id = "";
  editForm.room_id = "";
  editForm.invigilator_teacher_id = "";
  await loadOptions(value);
}

async function loadOptions(examId?: string) {
  const request = ++optionsRequest;
  offerings.value = [];
  optionsError.value = "";
  optionsLoading.value = true;
  try {
    const { data } = await getExamSessionOptions(examId || undefined);
    if (request !== optionsRequest) return;
    offerings.value = data.offerings || [];
    exams.value = data.exams || [];
    timeSlots.value = data.time_slots || [];
    rooms.value = data.rooms || [];
    teachers.value = data.teachers || [];
    statusOptions.value = data.statuses || [];
  } catch (error: any) {
    if (request !== optionsRequest) return;
    optionsError.value = getHttpErrorMessage(
      error,
      "考试选项未能加载，请点击重试",
    );
  } finally {
    if (request === optionsRequest) optionsLoading.value = false;
  }
}

async function loadRows() {
  listError.value = "";
  loading.value = true;
  try {
    const { data } = await getExamSessionList({
      exam_id: query.exam_id || undefined,
      status_code: query.status_code || undefined,
      from_date: query.from_date || undefined,
      to_date: query.to_date || undefined,
      page: query.page,
      page_size: query.page_size,
    });
    rows.value = data.list || [];
    total.value = data.total || 0;
  } catch (error: any) {
    rows.value = [];
    total.value = 0;
    listError.value = getHttpErrorMessage(error, "排考记录未能加载，请重试");
  } finally {
    loading.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  await loadRows();
});
</script>

<template>
  <ReListPresentation>
  <div v-loading="loading" class="exam-schedule list-page list-presentation-container">
    <div class="workflow-guide">
      <span>① 选择考试与日期</span><span>② 自动安排或手工排定</span
      ><span>③ 核对场次与成绩单</span>
    </div>
    <el-alert
      v-if="optionsError"
      :title="optionsError"
      type="error"
      :closable="false"
      show-icon
      ><el-button data-action="primary" link type="primary" @click="loadOptions()"
        >重新加载选项</el-button
      ></el-alert
    >
    <el-alert
      v-if="listError"
      :title="listError"
      type="error"
      :closable="false"
      show-icon
      ><el-button data-action="primary" link type="primary" @click="loadRows"
        >重新加载列表</el-button
      ></el-alert
    >
    <ReListHeading data-list-key="index-0" />
    <section class="list-query-panel">
      <section class="filter-bar list-filters">
        <el-select
          v-model="query.exam_id"
          class="field"
          clearable
          filterable
          placeholder="请选择考试"
        >
          <el-option
            v-for="item in exams"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="query.status_code"
          class="field"
          clearable
          placeholder="请选择状态"
        >
          <el-option
            v-for="item in statusOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-date-picker
          v-model="query.from_date"
          class="field"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="请选择开始日期"
        />
        <el-date-picker
          v-model="query.to_date"
          class="field"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="请选择结束日期"
        />
        <div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="search"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetQuery">重置</el-button>
        </div>
      </section>

      <el-alert
        v-if="query.exam_id && selectedExam"
        type="info"
        show-icon
        :closable="false"
        :title="`考试时间窗：${selectedExam.start_date || '未设置'} ~ ${selectedExam.end_date || '未设置'}`"
        description="考试场次必须落在该时间窗内；未设置时间窗时无法一键排考。"
      />

      <ReListTable
        :list-heading="false"
        list-key="index-0"
        :list-refresh="loadRows"
        :data="rows"
        border
        stripe
        row-key="id"
      >
        <el-table-column prop="session_date" label="日期" min-width="110">
          <template #default="{ row }">
            {{ row.session_date }}
            <small class="muted">（周{{ row.weekday }}）</small>
          </template>
        </el-table-column>
        <el-table-column prop="start_slot_name" label="节次" min-width="120"
          ><template #default="{ row }"
            >{{ row.start_slot_name
            }}<small v-if="row.consecutive_periods > 1" class="muted block"
              >连续 {{ row.consecutive_periods }} 节</small
            ></template
          ></el-table-column
        >
        <el-table-column prop="class_name" label="班级" min-width="120" />
        <el-table-column prop="course_name" label="课程" min-width="140" />
        <el-table-column prop="room_name" label="考场" min-width="120">
          <template #default="{ row }">{{
            row.room_name || "沿用固定教室"
          }}</template>
        </el-table-column>
        <el-table-column
          prop="invigilator_teacher_name"
          label="监考教师"
          min-width="110"
        >
          <template #default="{ row }">
            {{
              row.invigilator_teacher_name || row.lead_teacher_name || "未指定"
            }}
          </template>
        </el-table-column>
        <el-table-column prop="full_score" label="满分" width="90" align="right">
          <template #default="{ row }">{{ row.full_score }}</template>
        </el-table-column>
        <el-table-column label="成绩单" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.score_sheet_id" size="small" type="success"
              >已生成</el-tag
            >
            <el-tooltip
              v-else
              content="该班级学期内没有在班学生时不会生成成绩单；自动排考也可选择暂不生成。请先核对学生名单和排考选项。"
              ><el-tag size="small" type="info">未生成</el-tag></el-tooltip
            >
          </template>
        </el-table-column>
        <el-table-column prop="status_label" label="状态" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="STATUS_TAG[row.status_code] || 'info'">
              {{ row.status_label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="canManage" label="操作" width="260" fixed="right">
          <template #default="{ row }">
            <el-button
              data-list-action="edit"
              v-if="['draft', 'scheduled'].includes(row.status_code)"
              link
              type="primary"
              @click="openEdit(row)"
              >修改安排</el-button
            >
            <el-dropdown
              v-if="NEXT_STATUS[row.status_code]?.length"
              class="status-action"
              @command="(value: any) => changeStatus(row, value)"
            >
              <el-button data-action="neutral" link type="warning">场次操作</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    :data-action="['draft', 'cancelled', 'closed'].includes(next) ? 'warning' : 'primary'"
                    v-for="next in NEXT_STATUS[row.status_code]"
                    :key="next"
                    :command="next"
                  >
                    {{ STATUS_ACTION[next] }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button
              data-list-action="delete"
              v-if="['draft', 'cancelled'].includes(row.status_code)"
              link
              type="danger"
              @click="removeRow(row)"
              >删除</el-button
            >
          </template>
        </el-table-column>
        <template #empty>
          <el-empty v-if="loading" :image-size="60" description="加载中" />
          <el-empty
            v-else-if="!listError"
            :image-size="60"
            description="暂无排考记录；可点「一键排考」把考试按一节课铺进时间窗"
          />
        </template>

        <template #list-actions
          ><div class="hero-actions" v-if="canManage">
            <el-button data-action="primary" type="primary" @click="openPlan">一键排考</el-button>
            <el-button data-action="edit" @click="openEdit()">手工排定</el-button>
          </div></template
        >

        <template #list-pagination
          ><div class="pager">
            <ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              @current-change="loadRows"
              @size-change="search"
            /></div
        ></template>
      </ReListTable>
    </section>

    <!-- 一键排考 -->
    <el-dialog v-model="planVisible" title="一键排考" width="min(720px, 94vw)">
      <el-alert
        v-if="optionsError"
        :title="optionsError"
        type="error"
        :closable="false"
        show-icon
        ><el-button data-action="primary" link type="primary" @click="loadOptions(planForm.exam_id)"
          >重新加载选项</el-button
        ></el-alert
      >
      <el-alert
        v-if="planError"
        :title="planError"
        type="error"
        show-icon
        :closable="false"
      />
      <el-form label-width="110px">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="按考试日期自动使用正式课表，跨换版日期分别校验旧、新版本；已批准的停课、调休和调代课一并参与。"
          description="先设置考试日期范围（最多121天），再选择可用节次和考场。周末也可排考，系统会避开实际课程及已有考试。"
        />
        <el-form-item label="考试" required>
          <el-select
            v-model="planForm.exam_id"
            class="full"
            filterable
            placeholder="请选择考试"
            @change="onPlanExamChange"
          >
            <el-option
              v-for="item in exams"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="排考课程">
          <el-select
            v-model="planForm.offering_ids"
            class="full"
            multiple
            filterable
            collapse-tags
            placeholder="不选则安排本次考试学期的全部有效开课"
          >
            <el-option
              v-for="item in offerings"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <small class="muted block"
            >可以先选一门试排，确认后再安排其他课程。未选时会处理全部
            {{ offerings.length }} 项开课。</small
          >
        </el-form-item>
        <el-form-item label="排考窗口">
          <el-date-picker
            v-model="planForm.start_date"
            class="half"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="开始日期"
          />
          <span class="dash">至</span>
          <el-date-picker
            v-model="planForm.end_date"
            class="half"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="结束日期"
          />
        </el-form-item>
        <el-form-item label="可用节次">
          <el-select
            v-model="planForm.slot_ids"
            class="full"
            multiple
            collapse-tags
            placeholder="不选则在全部可排节次中查找空闲时间"
          >
            <el-option
              v-for="item in timeSlots"
              :key="item.value"
              :label="`${item.label} ${item.start_time || ''}`"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="可用考场">
          <el-select
            v-model="planForm.room_ids"
            class="full"
            multiple
            collapse-tags
            placeholder="不选＝优先用班级固定教室"
          >
            <el-option
              v-for="item in rooms"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="满分">
          <el-input-number
            v-model="planForm.full_score"
            :min="1"
            :max="1000"
            :precision="0"
          />
        </el-form-item>
        <el-form-item label="生成成绩单">
          <el-switch
            v-model="planForm.generate_sheets"
            active-text="同时生成成绩单与学生空行"
          />
        </el-form-item>
        <el-form-item label="覆盖重排">
          <el-switch
            v-model="planForm.overwrite"
            active-text="允许调整已排定场次；进行中、已结束和已取消场次会保留"
          />
        </el-form-item>
      </el-form>

      <el-alert
        v-if="planResult"
        :type="planResult.failed.length ? 'warning' : 'success'"
        show-icon
        :closable="false"
        :title="`已排定 ${planResult.planned} 场，未排 ${planResult.failed.length} 场`"
      />
      <ReListTable
        list-key="index-1"
        :list-controls="false"
        v-if="planResult?.failed.length"
        :data="planResult.failed"
        size="small"
        border
        class="failed-table"
      >
        <el-table-column prop="offering_no" label="开课计划" width="160" />
        <el-table-column prop="session_date" label="日期" width="110" />
        <el-table-column prop="reason" label="未排原因" min-width="220" />
      </ReListTable>

      <template #footer>
        <el-button data-action="neutral" @click="planVisible = false">关闭</el-button>
        <el-button
          data-action="primary"
          type="primary"
          :loading="submitting"
          :disabled="optionsLoading || !!optionsError"
          @click="submitPlan"
        >
          开始排考
        </el-button>
      </template>
    </el-dialog>

    <!-- 手工排定 -->
    <el-dialog
      v-model="editVisible"
      :title="editForm.id ? '修改考试安排' : '手工排定考试场次'"
      width="min(680px, 94vw)"
    >
      <el-alert
        v-if="optionsError"
        :title="optionsError"
        type="error"
        :closable="false"
        show-icon
        ><el-button data-action="primary" link type="primary" @click="loadOptions(editForm.exam_id)"
          >重新加载选项</el-button
        ></el-alert
      >
      <el-alert
        v-if="saveError"
        :title="saveError"
        type="error"
        show-icon
        :closable="false"
      />
      <el-form label-width="110px">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="按所选日期自动校验当天正式课表，包括已批准的停课、调休和调代课。请核对考试、课程、日期与节次后保存。"
        />
        <el-form-item label="考试" required>
          <el-select
            v-model="editForm.exam_id"
            :disabled="!!editForm.id"
            class="full"
            filterable
            @change="onEditExamChange"
          >
            <el-option
              v-for="item in exams"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="开课计划" required>
          <el-select
            v-model="editForm.offering_id"
            class="full"
            filterable
            :disabled="!!editForm.id || optionsLoading"
            :loading="optionsLoading"
            placeholder="搜索班级、课程或开课编号"
            no-data-text="该考试学期暂无可选开课，请先核对开课计划"
          >
            <el-option
              v-for="item in offerings"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </el-select>
          <small class="muted block">
            一门课一场考试；同一开课计划重复提交视为修改
          </small>
        </el-form-item>
        <el-form-item label="考试日期" required>
          <el-date-picker
            v-model="editForm.session_date"
            class="full"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择日期"
          />
        </el-form-item>
        <el-form-item label="节次" required>
          <el-select v-model="editForm.start_slot_id" class="full" filterable>
            <el-option
              v-for="item in timeSlots"
              :key="item.value"
              :label="`${item.label} ${item.start_time || ''}`"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="连续节数" required>
          <el-input-number
            v-model="editForm.consecutive_periods"
            :min="1"
            :max="8"
            :precision="0"
          />
          <small class="muted block"
            >从所选节次开始连续占用；系统会检查每一节的班级、教师和考场冲突。</small
          >
        </el-form-item>
        <el-form-item label="考场">
          <el-select
            v-model="editForm.room_id"
            class="full"
            clearable
            filterable
            placeholder="不选＝沿用班级固定教室"
          >
            <el-option
              v-for="item in rooms"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="监考教师">
          <el-select
            v-model="editForm.invigilator_teacher_id"
            class="full"
            clearable
            filterable
            placeholder="不选＝自动取主讲教师"
          >
            <el-option
              v-for="item in teachers"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="满分">
          <el-input-number
            v-model="editForm.full_score"
            :min="1"
            :max="1000"
            :precision="0"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="editForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="editVisible = false">取消</el-button>
        <el-button
          data-action="primary"
          type="primary"
          :disabled="optionsLoading || !!optionsError"
          :loading="submitting"
          @click="submitEdit"
        >
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.exam-schedule {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px;
}

.hero {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  padding: 20px;
  border-radius: 12px;
  background: var(--el-fill-color-light);
}

.hero h1 {
  margin: 4px 0 8px;
  font-size: 22px;
}

.hero p {
  margin: 0;
  color: var(--el-text-color-secondary);
}

.eyebrow {
  font-size: 12px;
  letter-spacing: 1px;
  color: var(--el-color-primary);
}

.hero-actions {
  display: flex;
  gap: 8px;
}

.filter-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}

.field {
  width: 200px;
}

.pager {
  display: flex;
  justify-content: flex-end;
}

.full {
  width: 100%;
}

.half {
  width: 180px;
}

.dash {
  margin: 0 8px;
}

.muted {
  color: var(--el-text-color-placeholder);
}

.block {
  display: block;
  margin-top: 4px;
}

.failed-table {
  margin-top: 12px;
}

.status-action {
  margin: 0 8px;
}
</style>

<style scoped>
.workflow-guide {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 28px;
  padding: 12px 20px;
  border-radius: 10px;
  background: var(--el-color-primary-light-9);
  color: var(--el-text-color-regular);
  font-size: 14px;
}
.hero {
  border: 1px solid var(--el-border-color-lighter);
}
:deep(.el-dialog__body) {
  max-height: 70vh;
  overflow-y: auto;
}
:deep(.el-alert) {
  margin-bottom: 12px;
}
.muted {
  color: var(--el-text-color-secondary);
}
</style>
