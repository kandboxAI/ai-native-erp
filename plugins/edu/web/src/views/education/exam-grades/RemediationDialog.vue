<script setup lang="ts">
import { ref, computed, watch } from "vue";
import dayjs from "dayjs";
import { ElMessage, ElMessageBox } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { saveExcelBlob } from "@plugins/inv/web/src/views/inventory/shared/utils/exportXlsxFromApi";
import {
  getRemediation,
  saveRemediation,
  remediationTemplate,
  importRemediation,
  type RemediationInput,
  type RemediationRow,
} from "@plugins/edu/web/src/api/gradeRemediation";
const props = defineProps<{ sheetId: string; canEntry: boolean }>();
const visible = defineModel<boolean>({ default: false });
type Editable = RemediationRow & { input: RemediationInput };
const rows = ref<Editable[]>([]);
const total = ref(0);
const page = ref(1);
const fullScore = ref(100);
const sheetStatus = ref("");
const unclassified = ref(0);
const date = ref(dayjs().format("YYYY-MM-DD"));
const loading = ref(false);
const saving = ref(false);
const error = ref("");
const importErrors = ref<{ row_number: number; message: string }[]>([]);
const fileInput = ref<HTMLInputElement>();
const canWrite = computed(
  () => props.canEntry && rows.value.some((row) => row.can_edit),
);
const filled = () =>
  rows.value.filter(
    (row) =>
      row.can_edit &&
      ((row.input.score_value !== undefined &&
        row.input.score_value !== null) ||
        row.input.is_absent),
  );
let sequence = 0;
async function load() {
  const request = ++sequence;
  loading.value = true;
  error.value = "";
  rows.value = [];
  total.value = 0;
  try {
    const { data } = await getRemediation(props.sheetId, page.value);
    if (request !== sequence) return;
    fullScore.value = Number(data.full_score);
    sheetStatus.value = data.sheet_status;
    unclassified.value = data.unclassified_count;
    total.value = data.total;
    rows.value = data.list.map((row) => ({
      ...row,
      input: {
        score_id: row.score_id,
        expected_latest_id: row.latest?.id || null,
        kind_key:
          row.state_key === "pending_retake"
            ? "retake"
            : row.latest?.kind_key || "makeup",
        attempt_date: date.value,
        score_value: undefined,
        is_absent: false,
        remark: "",
      },
    }));
  } catch (e) {
    if (request === sequence)
      error.value = getHttpErrorMessage(e, "补考重修名单加载失败，请重试");
  } finally {
    if (request === sequence) loading.value = false;
  }
}
async function save() {
  if (!date.value) {
    error.value = "请选择处理日期";
    return;
  }
  const inputs = filled().map((row) => ({
    ...row.input,
    attempt_date: date.value,
  }));
  if (!inputs.length) {
    ElMessage.warning("请先填写分数，或勾选本次缺考");
    return;
  }
  saving.value = true;
  error.value = "";
  importErrors.value = [];
  try {
    const { data } = await saveRemediation(props.sheetId, inputs);
    ElMessage.success(
      `已保存 ${data.saved} 人，${data.unchanged} 人与已存结果相同`,
    );
    await load();
  } catch (e) {
    error.value = getHttpErrorMessage(e, "保存失败，本页录入已保留");
  } finally {
    saving.value = false;
  }
}
async function discard() {
  if (saving.value) return false;
  if (!filled().length) return true;
  try {
    await ElMessageBox.confirm(
      "本页录入尚未保存，离开会丢失。是否继续？",
      "未保存的结果",
      {
        confirmButtonClass: "app-button-warning",
        confirmButtonText: "继续离开",
        cancelButtonText: "留在本页",
        type: "warning"
      },
    );
    return true;
  } catch {
    return false;
  }
}
async function close(done?: () => void) {
  if (await discard()) {
    if (done) done();
    else visible.value = false;
  }
}
async function changePage(next: number) {
  if (await discard()) {
    page.value = next;
    await load();
  }
}
async function download() {
  error.value = "";
  try {
    await saveExcelBlob(
      await remediationTemplate(props.sheetId, page.value),
      "补考重修名单.xlsx",
    );
  } catch (e) {
    error.value = getHttpErrorMessage(e, "模板下载失败，请重试");
  }
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || !(await discard())) return;
  saving.value = true;
  error.value = "";
  importErrors.value = [];
  try {
    const { data } = await importRemediation(props.sheetId, file);
    if (!data.valid) {
      importErrors.value = data.errors;
      error.value =
        "导入内容有误，本次整份未保存。请按下方行号修改后重新导入。";
    } else {
      ElMessage.success(`已导入 ${data.saved} 人，${data.unchanged} 人无变化`);
      await load();
    }
  } catch (e) {
    error.value = getHttpErrorMessage(e, "导入失败，本次未保存");
  } finally {
    saving.value = false;
  }
}
watch(
  () => [visible.value, props.sheetId],
  () => {
    sequence++;
    rows.value = [];
    total.value = 0;
    error.value = "";
    importErrors.value = [];
    loading.value = false;
    if (visible.value && props.sheetId) {
      page.value = 1;
      date.value = dayjs().format("YYYY-MM-DD");
      void load();
    }
  },
);
</script>
<template>
  <el-dialog
    v-model="visible"
    title="补考 / 重修名单与结果"
    width="min(1240px, 96vw)"
    append-to-body
    :before-close="close"
    :close-on-click-modal="false"
  >
    <el-alert
      v-if="sheetStatus && sheetStatus !== 'published'"
      class="mt-3"
      type="warning"
      :closable="false"
      title="原成绩未发布或已撤回，当前仅能查看已有处理历史。"
    />
    <el-alert
      v-if="unclassified"
      class="mt-3"
      type="warning"
      :closable="false"
      :title="`还有 ${unclassified} 条原成绩未匹配等级，未自动判定为不及格。请先核对并更正已发布等级。`"
    />
    <div class="remediation-toolbar">
      <template v-if="canWrite">
        <span>处理日期</span
        ><el-date-picker
          v-model="date"
          value-format="YYYY-MM-DD"
          type="date"
          :disabled="saving"
        />
        <el-button data-action="export" :disabled="saving || loading" @click="download"
          >下载本页录分模板</el-button
        >
        <el-button data-list-action="import" :disabled="saving || loading" @click="fileInput?.click()"
          >导入结果</el-button
        >
        <input
          ref="fileInput"
          type="file"
          accept=".xlsx"
          hidden
          @change="upload"
        />
      </template>
      <span class="remediation-summary"
        >满分 {{ fullScore }} · 共 {{ total }} 人</span
      >
    </div>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
      ><el-button data-action="primary" v-if="!rows.length" link @click="load"
        >重新加载</el-button
      ></el-alert
    >
    <ReListTable list-key="RemediationDialog-0" :list-controls="false" v-if="importErrors.length" :data="importErrors" max-height="180"
      ><el-table-column
        prop="row_number"
        label="Excel行号"
        width="110" /><el-table-column prop="message" label="修改提示"
    /></ReListTable>
    <ReListTable list-key="RemediationDialog-1" :list-controls="false" :list-refresh="load"
      v-loading="loading"
      :data="rows"
      stripe
      class="mt-3"
      empty-text="暂无需要补考、重修的学生或历史记录"
    >
      <el-table-column type="expand"
        ><template #default="{ row }"
          ><div class="attempt-history">
            <h4>历次处理结果（最新在前）</h4>
            <el-empty
              v-if="!row.history.length"
              description="尚未录入处理结果"
              :image-size="50"
            /><ReListTable list-key="RemediationDialog-2" :list-controls="false" v-else :data="row.history" border
              ><el-table-column
                prop="attempt_date"
                label="处理日期"
                width="120"
              /><el-table-column
                prop="kind_label"
                label="类型"
                width="80"
              /><el-table-column label="结果" width="100"
                ><template #default="{ row: attempt }">{{
                  attempt.is_absent ? "缺考" : `${attempt.score_value} 分`
                }}</template></el-table-column
              ><el-table-column label="是否通过" width="100"
                ><template #default="{ row: attempt }">{{
                  attempt.is_passed ? "已通过" : "未通过"
                }}</template></el-table-column
              ><el-table-column
                prop="remark"
                label="说明"
                min-width="140"
              /><el-table-column
                prop="actor_name"
                label="录入人"
                width="110"
              /><el-table-column label="录入时间" width="170"
                ><template #default="{ row: attempt }">{{
                  dayjs(attempt.recorded_at).format("YYYY-MM-DD HH:mm")
                }}</template></el-table-column
              ></ReListTable
            >
          </div></template
        ></el-table-column
      >
      <el-table-column prop="student_name" label="学生" min-width="150"
        ><template #default="{ row }"
          ><strong>{{ row.student_name }}</strong>
          <div class="student-no">{{ row.student_no }}</div></template
        ></el-table-column
      >
      <el-table-column prop="source_is_absent" label="原成绩" width="85"
        ><template #default="{ row }">{{
          row.source_is_absent ? "缺考" : (row.source_score ?? "—")
        }}</template></el-table-column
      >
      <el-table-column prop="reason_label" label="入单原因" width="90" />
      <el-table-column prop="state_label" label="跟踪状态" min-width="130"
        ><template #default="{ row }"
          ><el-tag :type="row.state_key === 'passed' ? 'success' : 'warning'">{{
            row.state_label
          }}</el-tag></template
        ></el-table-column
      >
      <el-table-column prop="latest" label="最近结果" width="100"
        ><template #default="{ row }">{{
          !row.latest
            ? "未录入"
            : row.latest.is_absent
              ? "缺考"
              : `${row.latest.score_value} 分`
        }}</template></el-table-column
      >
      <el-table-column v-if="canWrite" label="本次类型" width="110"
        ><template #default="{ row }"
          ><el-select
            v-model="row.input.kind_key"
            :disabled="!row.can_edit || saving"
            ><el-option label="补考" value="makeup" /><el-option
              label="重修"
              value="retake" /></el-select></template
      ></el-table-column>
      <el-table-column v-if="canWrite" label="本次分数" width="125"
        ><template #default="{ row }"
          ><el-input-number
            v-model="row.input.score_value"
            :min="0"
            :max="fullScore"
            :precision="1"
            :controls="false"
            :disabled="!row.can_edit || row.input.is_absent || saving"
            style="width: 100%"
            aria-label="本次分数" /></template
      ></el-table-column>
      <el-table-column v-if="canWrite" label="本次缺考" width="85"
        ><template #default="{ row }"
          ><el-checkbox
            v-model="row.input.is_absent"
            :disabled="!row.can_edit || saving"
            aria-label="本次缺考" /></template
      ></el-table-column>
      <el-table-column v-if="canWrite" label="本次说明" min-width="160"
        ><template #default="{ row }"
          ><el-input
            v-model="row.input.remark"
            maxlength="500"
            :disabled="!row.can_edit || saving"
            placeholder="可填写录入或更正说明" /></template
      ></el-table-column>
    </ReListTable>
    <ReListPagination

      :current-page="page"
      :total="total"
      :page-size="50"
      class="mt-4"
      @current-change="changePage"
    />
    <template #footer
      ><el-button data-action="neutral" :disabled="saving" @click="close()">关闭</el-button
      ><el-button
        data-action="primary"
        v-if="canWrite"
        type="primary"
        :loading="saving"
        :disabled="loading"
        @click="save"
        >保存本页已填结果</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped>
.remediation-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin: 18px 0;
}
.remediation-toolbar :deep(.el-date-editor) {
  width: 155px;
}
.remediation-summary,
.student-no {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.student-no {
  margin-top: 5px;
}
.attempt-history {
  padding: 16px 22px;
  background: var(--el-fill-color-light);
}
.attempt-history h4 {
  margin: 0 0 12px;
}
</style>
