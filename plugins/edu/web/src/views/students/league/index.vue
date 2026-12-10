<template>
  <ReListPresentation>
  <div class="daily-page list-page list-presentation-container">
    <PureTableBar
      title="团委工作"
      :columns="columns"
      table-key="student-league-v2"
      @refresh="refresh"
    >
      <template #buttons>
        <el-button v-if="canReadMaterials" :loading="feeConfigLoading" @click="openFeeConfig">团费缴纳配置</el-button>
        <el-button
          v-if="canAdvance && canReadMaterials"
          type="primary"
          :disabled="!progressReady"
          @click="openRegistration"
        >批量登记入团</el-button>
        <el-button data-action="primary" type="primary" :loading="reminding" @click="openRemind()"
          >团员通知</el-button
        >
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="关键字">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入姓名 / 班级"
              class="w-50!"
              @keyup.enter="onSearch"
            />
          </el-form-item>
          <el-form-item label="班级">
            <el-select
              v-model="query.class_name"
              clearable
              placeholder="请选择班级"
              class="w-40!"
            >
              <el-option
                v-for="item in classOptions"
                :key="item"
                :label="item"
                :value="item"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="团青进度">
            <el-select
              v-model="query.league_stage"
              clearable
              placeholder="请选择团青进度"
              class="w-40!"
            >
              <el-option
                v-for="item in stageOptions"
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
        <el-alert v-if="progressError" :title="progressError" type="error" :closable="false" show-icon class="mb-3" />
        <p v-else-if="!canAdvance" class="form-note">当前账号缺少学生编辑权限，无法登记入团进度。</p>
        <ReListTable
          list-key="index-0"
          :list-local-data="filteredRows"
          :list-page="pagination.currentPage"
          :list-page-size="pagination.pageSize"
          @sort-change="pagination.currentPage = 1"
          engine="pure"
          :list-refresh="refresh"
          stripe
          adaptive
          align-whole="center"
          row-key="name"
          showOverflowTooltip
          :size="size"
          :data="pagedRows"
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
          <template #league_stage="{ row }">
            <el-tag
              :type="stageTag(row.league_stage) || 'info'"
              effect="plain"
              >{{ row.league_stage }}</el-tag
            >
          </template>
          <template #operation="{ row }">
            <el-button v-if="canReadMaterials && canAdvance && row.league_stage === '已交入团志愿书'"
              link type="primary" :loading="receivingStudent === row.name" :disabled="!!receivingStudent || !progressReady"
              @click="confirmVolunteerReceipt(row)">确认收到入团志愿书</el-button>
            <el-button v-if="canReadMaterials && canAdvance && row.league_stage === '已是团员'" link type="primary" @click="openCertificate(row)">登记领证</el-button>
            <el-button v-if="canReadMaterials && row.league_stage !== '未申请'" link type="primary"
              @click="openMaterials(row)">办理材料</el-button>
            <el-button
              data-action="primary"
              v-if="canDraft && row.league_stage === '未申请'"
              link
              type="primary"
              @click="openDoc(row, 'application')"
              >起草申请书</el-button
            >
            <el-button
              data-action="primary"
              v-if="
                canDraft && (row.league_stage === '已交申请书' || row.league_stage === '待谈话' ||
                row.league_stage === '待交志愿书')
              "
              link
              type="primary"
              @click="openDoc(row, 'volunteer')"
              >起草志愿书</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>

    <el-dialog
      v-model="registrationVisible"
      title="批量登记入团"
      width="min(720px, 94vw)"
      append-to-body
      :close-on-click-modal="false"
      :close-on-press-escape="!registering"
      :show-close="!registering"
    >
      <div v-loading="registering">
        <el-form inline class="erp-query-form">
          <el-form-item label="入团月份" required>
            <el-date-picker v-model="registrationDate" type="month" value-format="YYYY-MM" />
          </el-form-item>
        </el-form>
        <p class="mb-2">
          已选 {{ registrationSelection.length }} / {{ registrationCandidates.length }} 人
          <span v-if="registrationSelection.length > registrationLimit">，每批最多 {{ registrationLimit }} 人。</span>
        </p>
        <el-table
          v-if="registrationVisible"
          :data="registrationCandidates"
          row-key="name"
          max-height="420"
          empty-text="当前筛选范围内暂无待入团登记的学生"
          @selection-change="registrationSelection = $event"
        >
          <el-table-column type="selection" width="52" />
          <el-table-column prop="student_name" label="姓名" min-width="100" />
          <el-table-column prop="student_no" label="学号" min-width="120" />
          <el-table-column prop="student_group" label="班级" min-width="150" />
        </el-table>
      </div>
      <template #footer>
        <div class="erp-form-actions">
          <el-button :disabled="registering" @click="registrationVisible = false">取消</el-button>
          <el-button type="primary" :loading="registering" :disabled="!canSubmitRegistration" @click="registerMembers">
            确认登记（已选 {{ registrationSelection.length }} 人）
          </el-button>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="materialsVisible" title="入团办理材料" width="640px">
      <template v-if="materials">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="申请说明">{{ materials.application_text || "—" }}</el-descriptions-item>
          <el-descriptions-item label="入团志愿书">{{ materials.has_volunteer_registration ? "已确认上交" : "待确认上交" }}</el-descriptions-item>
          <el-descriptions-item label="附件">
            <a v-for="file in materials.attachments" :key="file.id" :href="file.url" target="_blank" rel="noopener">{{ file.file_name }} </a>
          </el-descriptions-item>
          <el-descriptions-item v-if="materials.interview_log_id" label="团委谈心谈话">
            <a :href="`#/students/tasks?log_id=${materials.interview_log_id}`">查看谈话记录</a>
          </el-descriptions-item>
        </el-descriptions>
      </template>
    </el-dialog>
    <el-dialog v-model="feeConfigVisible" title="团费缴纳配置" width="min(640px, 94vw)" :close-on-click-modal="false">
      <el-form label-position="top">
        <el-form-item label="每年通知日期" required>
          <el-date-picker v-model="feeNoticeDate" type="date" format="MM月DD日" value-format="MM-DD" :clearable="false" />
        </el-form-item>
        <el-form-item label="每月团费（元/人）" required>
          <el-input-number v-model="feeMonthlyAmount" :min="0.01" :max="999999999" :precision="2" :step="0.1" :disabled="feeConfigSaving" />
        </el-form-item>
        <p class="form-note">每年自动通知团员和班主任。当年入团从入团当月计至12月，往年入团按12个月计算。请先补齐入团时间。新配置用于后续通知，当年已发送的通知不会重复发送。</p>
        <el-form-item label="通知模板">
          <el-input :model-value="feeNoticeTemplate.content" type="textarea" :rows="4" readonly />
        </el-form-item>
        <el-form-item label="通知预览（示例：7月入团，共6个月）">
          <el-alert :title="feePreview.title" :description="feePreview.content" type="info" :closable="false" />
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="erp-form-actions">
          <el-button :disabled="feeConfigSaving" @click="feeConfigVisible = false">取消</el-button>
          <el-button type="primary" :loading="feeConfigSaving" @click="saveFeeConfig">保存</el-button>
        </div>
      </template>
    </el-dialog>
    <el-dialog v-model="certificateVisible" title="团员证领取时间" width="min(420px, 94vw)" :close-on-click-modal="false">
      <el-form label-position="top">
        <el-form-item label="领取月份">
          <el-date-picker v-model="certificateMonth" type="month" value-format="YYYY-MM" clearable />
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="erp-form-actions">
          <el-button :disabled="certificateSaving" @click="certificateVisible = false">取消</el-button>
          <el-button type="primary" :loading="certificateSaving" @click="saveCertificate">保存</el-button>
        </div>
      </template>
    </el-dialog>
    <el-dialog v-model="remindVisible" title="团员通知" width="640px">
      <el-form label-width="88px">
        <el-form-item label="发送范围">
          <el-select v-model="remindForm.stages" multiple placeholder="请选择团青进度" class="w-full">
            <el-option v-for="stage in noticeStages" :key="stage.value" v-bind="stage" />
          </el-select>
        </el-form-item>
        <el-form-item label="标题" required>
          <el-input v-model="remindForm.title" />
        </el-form-item>
        <el-form-item label="内容" required>
          <el-input v-model="remindForm.content" type="textarea" :rows="5" />
        </el-form-item>
      </el-form>
      <p class="dialog-note">
        通知发送给所选团青进度下、当前数据范围内的在籍学生。没有登录账号的学生无法接收。
      </p>
      <template #footer>
        <el-button data-action="neutral" @click="remindVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="reminding" @click="submitRemind"
          >发送</el-button
        >
      </template>
    </el-dialog>

    <el-dialog
      v-model="docVisible"
      :title="docKind === 'volunteer' ? '起草入团志愿书' : '起草入团申请书'"
      width="760px"
      :close-on-click-modal="false"
      :close-on-press-escape="!generating && !savingDraft"
      :show-close="!generating && !savingDraft"
    >
      <p v-if="docStudent" class="doc-meta">
        {{ docStudent.student_name }}
        的写作参考稿。AI仅参考最新完整文本画像，生成后请核对编辑，保存后学生可只读查看；清空并保存可恢复通用模板。
      </p>
      <p v-if="docPortraitVersion" class="doc-meta">生成依据：文本画像 v{{ docPortraitVersion }}。本次生成尚未保存给学生。</p>
      <el-input
        v-model="docText"
        v-loading="generating || loadingDraft"
        type="textarea"
        maxlength="20000"
        :rows="16"
        :disabled="generating || loadingDraft || savingDraft"
        placeholder="可手动填写，或点击「根据画像生成」。没有文本画像时，请先生成学生画像。"
      />
      <template #footer>
        <div class="erp-form-actions">
        <el-button data-action="neutral" :disabled="generating || savingDraft" @click="docVisible = false">关闭</el-button>
        <el-button data-action="warning" :loading="generating" :disabled="!draftLoaded || loadingDraft || savingDraft" @click="runGenerate"
          >{{ docText.trim() ? "重新生成" : "根据画像生成" }}</el-button
        >
        <el-button data-action="neutral" :disabled="!docText || generating" @click="copyDoc"
          >复制草稿</el-button
        >
        <el-button v-if="canDraft" type="primary" :loading="savingDraft"
          :disabled="!draftLoaded || generating" @click="saveDoc"
        >{{ docText.trim() ? "保存给学生查看" : "恢复通用模板" }}</el-button>
        </div>
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ElMessageBox } from "element-plus";
import { useRoute } from "vue-router";
import { PureTableBar } from "@/components/RePureTableBar";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import {
  advanceLeagueProgress,
  getLeagueMaterials,
  getLeagueDraft,
  saveLeagueDraft,
  generateLeagueDraft,
  getLeagueProgress,
  getEduList,
  remindLeagueFees,
  getLeagueFeeSettings,
  saveLeagueFeeSettings,
  saveLeagueCertificateMonth,
  type LeagueProgressCode
} from "@plugins/edu/web/src/api/education";
import {
  deriveLeagueStage,
  stageOptions,
  stageTag,
  type LeagueDocKind,
  type LeagueStage,
  type LeagueStudent
} from "@plugins/edu/web/src/views/students/league/mock";

defineOptions({ name: "StuLeague" });

const route = useRoute();
const registrationOrg = computed(() => ["volunteer_received", "volunteer_submitted"].includes(String(route.query.stage)) ? route.query.org_id : undefined);
const rows = ref<LeagueStudent[]>([]);
const reminding = ref(false);
const canAdvance = computed(() => hasPerms("student:list") && hasPerms("student:update"));
const canDraft = computed(() => canAdvance.value && hasPerms("student_league:draft"));
const canReadMaterials = computed(() => hasPerms("student_league:register"));
const receivingStudent = ref("");
async function confirmVolunteerReceipt(row: LeagueStudent) {
  if (receivingStudent.value) return;
  try {
    await ElMessageBox.confirm(`确认已收到${row.student_name}的纸质入团志愿书？确认后可办理入团登记。`, "确认收到入团志愿书", { type: "warning" });
  } catch { return; }
  receivingStudent.value = row.name;
  try {
    await advanceLeagueProgress([row.name], "volunteer_received");
    message("已确认收到，可办理入团登记", { type: "success" });
    await refresh();
  } catch (error) {
    message(getHttpErrorMessage(error, "确认收件失败"), { type: "error" });
  } finally { receivingStudent.value = ""; }
}
const materialsVisible = ref(false);
const materials = ref<Awaited<ReturnType<typeof getLeagueMaterials>>["data"]>();
async function openMaterials(row: LeagueStudent) {
  try {
    const { data } = await getLeagueMaterials(row.name);
    materials.value = data;
    materialsVisible.value = true;
  } catch (error) {
    message(getHttpErrorMessage(error, "读取入团办理材料失败"), { type: "error" });
  }
}
const progressReady = ref(false);
const progressError = ref("");
const registrationLimit = 200;
const registrationVisible = ref(false);
const registering = ref(false);
const registrationDate = ref("");
const registrationSelection = ref<LeagueStudent[]>([]);
const stageLabels: Partial<Record<LeagueProgressCode | "application_approving", LeagueStage>> = {
  application_submitted: "已交申请书",
  application_approving: "申请审批中",
  volunteer_pending: "待交志愿书",
  interview_pending: "待谈话",
  volunteer_submitted: "已交入团志愿书",
  interview_completed: "已交入团志愿书",
  volunteer_received: "待入团登记",
  rejected: "申请已驳回"
};
const query = reactive({
  keyword: "",
  class_name: "",
  league_stage: (route.query.stage === "volunteer_received" ? "待入团登记" : route.query.stage === "volunteer_submitted" ? "已交入团志愿书" : "") as "" | LeagueStage
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const noticeStages = [
  { value: "not_applied", label: "未申请" }, { value: "application_submitted", label: "申请审批中" },
  { value: "rejected", label: "申请已驳回" }, { value: "volunteer_pending", label: "待交志愿书" },
  { value: "interview_pending", label: "待谈话" }, { value: "volunteer_submitted", label: "已交入团志愿书" },
  { value: "interview_completed", label: "已交入团志愿书（旧流程）" }, { value: "volunteer_received", label: "待入团登记" },
  { value: "joined", label: "已是团员" },
];
const certificateVisible = ref(false);
const certificateMonth = ref<string | null>("");
const certificateStudent = ref("");
const certificateSaving = ref(false);
function openCertificate(row: LeagueStudent) {
  certificateStudent.value = row.name;
  certificateMonth.value = row.league_certificate_received_date || null;
  certificateVisible.value = true;
}
async function saveCertificate() {
  if (certificateSaving.value) return;
  certificateSaving.value = true;
  try {
    await saveLeagueCertificateMonth(certificateStudent.value, certificateMonth.value ? `${certificateMonth.value}-01` : null);
    certificateVisible.value = false;
    message("团员证领取时间已保存", { type: "success" });
    await refresh();
  } catch (error) {
    message(getHttpErrorMessage(error, "保存失败"), { type: "error" });
  } finally {
    certificateSaving.value = false;
  }
}
const remindVisible = ref(false);
const feeConfigVisible = ref(false);
const feeConfigLoading = ref(false);
const feeConfigSaving = ref(false);
const feeNoticeDate = ref("12-15");
const feeMonthlyAmount = ref<number>(0.2);
const feeNoticeTemplate = reactive({ title: "", content: "" });
const feePreview = computed(() => {
  const values: Record<string, string> = {
    name: "示例学生", year: String(new Date().getFullYear()), months: "6",
    monthly_fee: Number(feeMonthlyAmount.value || 0).toFixed(2),
    amount: (Math.round(Number(feeMonthlyAmount.value || 0) * 100) * 6 / 100).toFixed(2)
  };
  const render = (text: string) => text.replace(/\{(\w+)\}/g, (match, key) => values[key] ?? match);
  return { title: render(feeNoticeTemplate.title), content: render(feeNoticeTemplate.content) };
});
async function openFeeConfig() {
  feeConfigLoading.value = true;
  try {
    const { data } = await getLeagueFeeSettings();
    feeNoticeDate.value = `${String(data.month).padStart(2, "0")}-${String(data.day).padStart(2, "0")}`;
    feeMonthlyAmount.value = Number(data.monthly_fee ?? 0.2);
    feeNoticeTemplate.title = data.notice_title || "";
    feeNoticeTemplate.content = data.notice_content || "";
    feeConfigVisible.value = true;
  } catch (error) {
    message(getHttpErrorMessage(error, "读取团费配置失败"), { type: "error" });
  } finally {
    feeConfigLoading.value = false;
  }
}
async function saveFeeConfig() {
  if (!feeNoticeDate.value || feeConfigSaving.value) return;
  if (!Number.isFinite(feeMonthlyAmount.value) || feeMonthlyAmount.value <= 0) {
    message("请填写大于0的每月团费", { type: "warning" });
    return;
  }
  const [month, day] = feeNoticeDate.value.split("-").map(Number);
  feeConfigSaving.value = true;
  try {
    await saveLeagueFeeSettings({ month, day, monthly_fee: feeMonthlyAmount.value });
    feeConfigVisible.value = false;
    message("团费缴纳配置已保存", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "保存团费配置失败"), { type: "error" });
  } finally {
    feeConfigSaving.value = false;
  }
}
const remindForm = reactive({
  title: "",
  content: "",
  stages: ["joined"] as string[]
});
const docVisible = ref(false);
const docKind = ref<LeagueDocKind>("application");
const docStudent = ref<LeagueStudent | null>(null);
const docText = ref("");
const docPortraitVersion = ref<number | null>(null);
const generating = ref(false);
const loadingDraft = ref(false);
const savingDraft = ref(false);
const draftLoaded = ref(false);

const columns: TableColumnList = [
  { prop: "student_no", label: "学号", minWidth: 120 },
  { prop: "student_name", label: "姓名", minWidth: 100 },
  { prop: "student_group", label: "班级", minWidth: 120 },
  { prop: "admissions_teacher", label: "班主任", minWidth: 90 },
  { prop: "political_status", label: "政治面貌", minWidth: 100 },
  {
    prop: "league_stage",
    label: "团青进度",
    minWidth: 120,
    slot: "league_stage"
  },
  { prop: "league_join_date", label: "入团时间", minWidth: 120 },
  { prop: "league_certificate_received_date", label: "团员证领取时间", minWidth: 150 },
  { label: "操作", width: 230, fixed: "right", slot: "operation" }
];

const classOptions = computed(() =>
  [
    ...new Set(rows.value.map(item => item.student_group).filter(Boolean))
  ].sort()
);

const filteredRows = computed(() => {
  const keyword = query.keyword.trim();
  return rows.value.filter(row => {
    return (
      (!registrationOrg.value || row.org_id === registrationOrg.value) &&
      (!keyword ||
        `${row.student_no}${row.student_name}${row.student_group}${row.admissions_teacher}`.includes(
          keyword
        )) &&
      (!query.class_name || row.student_group === query.class_name) &&
      (!query.league_stage || row.league_stage === query.league_stage)
    );
  });
});

const pagedRows = computed(() => {
  const start = (pagination.currentPage - 1) * pagination.pageSize;
  return filteredRows.value.slice(start, start + pagination.pageSize);
});

const registrationCandidates = computed(() => filteredRows.value.filter(row => row.league_stage === "待入团登记"));
const canSubmitRegistration = computed(() => !!registrationDate.value &&
  registrationSelection.value.length > 0 && registrationSelection.value.length <= registrationLimit);

watch(
  filteredRows,
  list => {
    pagination.total = list.length;
    const maxPage = Math.max(
      1,
      Math.ceil(list.length / pagination.pageSize) || 1
    );
    if (pagination.currentPage > maxPage) pagination.currentPage = maxPage;
  },
  { immediate: true }
);

function mapRow(row: Record<string, any>): LeagueStudent {
  return {
    name: row.id || row.name,
    org_id: row.org_id || "",
    student_no: row.student_no || "",
    student_name: row.student_name || row.full_name || "",
    gender: row.gender || "",
    student_group: row.class_name || row.student_group_name || "",
    admissions_teacher: row.head_teacher_name || "",
    political_status: row.political_status || "群众",
    league_stage: deriveLeagueStage(row),
    league_join_date: row.league_join_date
      ? String(row.league_join_date).slice(0, 7)
      : "",
    league_certificate_received_date: row.league_certificate_received_date ? String(row.league_certificate_received_date).slice(0, 7) : "",
    enrollment_status: row.status_code
      ? (row.status_code === "enrolled" ? "在籍" : row.status_code)
      : row.enrollment_status || "在籍"
  };
}

async function refresh() {
  progressReady.value = false;
  progressError.value = "";
  const progress = getLeagueProgress().then(result => ({ data: result.data })).catch(error => ({ error }));
  const list: LeagueStudent[] = [];
  let page = 1;
  let total = 0;
  do {
    const res = await getEduList({
      entity: "student",
      page,
      page_size: 100
    });
    const data = ((res as any)?.data || {}) as {
      list?: Record<string, any>[];
      total?: number;
    };
    total = Number(data.total || 0);
    if (!data.list?.length) break;
    list.push(...data.list.map(mapRow));
    page += 1;
  } while (list.length < total);
  const result = await progress;
  rows.value = list.filter(item => item.enrollment_status === "在籍");
  if ("error" in result) {
    progressError.value = getHttpErrorMessage(result.error, "入团进度加载失败，请刷新后重试");
    return;
  }
  rows.value = rows.value.map(item => ({ ...item, league_stage: item.league_stage === "已是团员"
    ? item.league_stage : stageLabels[result.data[item.name]] ?? item.league_stage }));
  progressReady.value = true;
}

function openRegistration() {
  registrationDate.value = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date()).slice(0, 7);
  registrationSelection.value = [];
  registrationVisible.value = true;
}

async function registerMembers() {
  if (registering.value || !canSubmitRegistration.value) return;
  const studentIds = registrationSelection.value.map(row => row.name);
  registering.value = true;
  try {
    const { data } = await advanceLeagueProgress(studentIds, "joined", `${registrationDate.value}-01`);
    registrationVisible.value = false;
    message(`已登记 ${data.updated_count} 名学生入团`, { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "入团登记失败"), { type: "error" });
    return;
  } finally {
    registering.value = false;
  }
  try {
    await refresh();
  } catch (error) {
    message(getHttpErrorMessage(error, "登记已保存，名单刷新失败"), { type: "error" });
  }
}

function onSearch() {
  pagination.currentPage = 1;
}

function resetQuery() {
  Object.assign(query, { keyword: "", class_name: "", league_stage: "" });
  pagination.currentPage = 1;
}

function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  pagination.currentPage = 1;
}

function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
}

function openRemind() {
  remindForm.title = "";
  remindForm.content = "";
  remindForm.stages = ["joined"];
  remindVisible.value = true;
}

async function submitRemind() {
  if (!remindForm.title.trim() || !remindForm.content.trim() || !remindForm.stages.length) {
    message("请选择通知人群并填写标题和内容", { type: "warning" });
    return;
  }
  reminding.value = true;
  try {
    const { data } = await remindLeagueFees({
      title: remindForm.title.trim(),
      content: remindForm.content.trim(),
      stages: remindForm.stages
    });
    const missed = data.unmatched_names.length
      ? `，${data.unmatched_names.length} 人没有登录账号未收到`
      : "";
    message(`已向 ${data.recipient_count} 名学生发送通知${missed}`, {
      type: "success"
    });
    remindVisible.value = false;
  } catch (error) {
    message(getHttpErrorMessage(error, "发送失败"), { type: "error" });
  } finally {
    reminding.value = false;
  }
}

async function openDoc(row: LeagueStudent, kind: LeagueDocKind) {
  if (!canDraft.value || loadingDraft.value || savingDraft.value || generating.value) return;
  docKind.value = kind;
  docStudent.value = row;
  docText.value = "";
  docPortraitVersion.value = null;
  docVisible.value = true;
  draftLoaded.value = false;
  loadingDraft.value = true;
  try {
    const { data } = await getLeagueDraft(row.name, kind);
    draftLoaded.value = true;
    if (data.content) docText.value = data.content;
  } catch (error) {
    message(getHttpErrorMessage(error, "草稿加载失败，请重新打开"), { type: "error" });
  } finally {
    loadingDraft.value = false;
  }
}

async function saveDoc() {
  if (!canDraft.value || !docStudent.value || !draftLoaded.value || generating.value || savingDraft.value) return;
  savingDraft.value = true;
  try {
    const { data } = await saveLeagueDraft(docStudent.value.name, docKind.value, docText.value.trim());
    docText.value = data.content;
    docPortraitVersion.value = null;
    message(data.content ? "已保存，学生可在小程序查看" : "已恢复通用模板", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "草稿保存失败"), { type: "error" });
  } finally {
    savingDraft.value = false;
  }
}

async function runGenerate() {
  if (!canDraft.value || !docStudent.value || !draftLoaded.value || generating.value || loadingDraft.value || savingDraft.value) return;
  generating.value = true;
  try {
    const { data } = await generateLeagueDraft(docStudent.value.name, docKind.value);
    docText.value = data.content;
    docPortraitVersion.value = data.portrait_version;
  } catch (error) {
    message(getHttpErrorMessage(error, "文书起草失败，请稍后重试"), { type: "error" });
  } finally {
    generating.value = false;
  }
}

async function copyDoc() {
  try {
    await navigator.clipboard.writeText(docText.value);
    message("已复制草稿", { type: "success" });
  } catch {
    message("复制失败，请手动选择文本", { type: "warning" });
  }
}

watch(() => route.fullPath, () => {
  if (["volunteer_received", "volunteer_submitted"].includes(String(route.query.stage))) {
    query.league_stage = route.query.stage === "volunteer_submitted" ? "已交入团志愿书" : "待入团登记";
    pagination.currentPage = 1;
    void refresh();
  }
});
onMounted(() => refresh());
</script>

<style scoped>
.daily-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 12px;
}

.form-note,
.dialog-note,
.doc-meta {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.dialog-note {
  margin: 0 0 8px 88px;
}

.doc-meta {
  margin-bottom: 10px;
}

</style>
