<script setup lang="ts">
import dayjs from "dayjs";
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { getEduOptions } from "../../../api/education";
import {
  matrixGet,
  matrixPost,
  matrixRead,
  matrixTemplate,
  type MatrixRecord,
} from "../../../api/educationOfferingMatrix";

import CourseAssignmentBoard from "./CourseAssignmentBoard.vue";
import TeachingAssignment from "./TeachingAssignment.vue";
defineOptions({ name: "EduOfferingMatrixImport" });
const route = useRoute(),
  router = useRouter();
const busy = ref(false),
  step = ref(0),
  file = ref<File>(),
  input = ref<HTMLInputElement>(),
  doc = ref<MatrixRecord>(),
  choices = ref<MatrixRecord>({
    terms: [],
    classes: [],
    courses: [],
    groups: [],
    teachers: [],
    capabilities: [],
    profiles: [],
    existing_offerings: [],
  }),
  schools = ref<MatrixRecord[]>([]);
const selection = reactive({
  org_id: "",
  term_id: String(route.query.term_id || ""),
  sheet_name: "",
});
const sheetNames = ref<string[]>([]),
  parseErrors = ref<MatrixRecord[]>([]),
  review = ref<MatrixRecord>(),
  result = ref<MatrixRecord>();
const changePage = ref(1),
  errorPage = ref(1);
const historyOpen = ref(false),
  historyRows = ref<MatrixRecord[]>([]),
  historyTotal = ref(0),
  historyPage = ref(1);
async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e));
  } finally {
    busy.value = false;
  }
}
const courseMap = computed(
  () =>
    new Map<string, MatrixRecord>(
      (choices.value.courses || []).map((c) => [c.id, c]),
    ),
);
const classMap = computed(
  () =>
    new Map<string, MatrixRecord>(
      (choices.value.classes || []).map((c) => [c.id, c]),
    ),
);
const flat = computed(() =>
  (doc.value?.classes || []).flatMap((r: MatrixRecord) =>
    r.cells.map((cell: MatrixRecord) => ({
      key: `${r.row_no}:${cell.column_no}`,
      row: r,
      cell,
      class_name: classMap.value.get(r.class_id)?.name || r.source_class_name,
      course_name:
        courseMap.value.get(cell.course_id)?.name || cell.source_course_path,
    })),
  ),
);
function invalidate() {
  review.value = undefined;
  result.value = undefined;
}
async function loadOptions() {
  const r = await matrixGet("/options", {
    org_id: selection.org_id || undefined,
    term_id: selection.term_id || undefined,
  });
  choices.value = r.data;
  selection.org_id = r.data.org_id;
}
async function organizationChanged() {
  selection.term_id = "";
  selection.sheet_name = "";
  sheetNames.value = [];
  await run(loadOptions);
}
async function pick(e: Event) {
  const el = e.target as HTMLInputElement;
  const f = el.files?.[0];
  el.value = "";
  if (!f) return;
  if (f.size > 10 * 1024 * 1024) {
    ElMessage.error("文件不能超过10MB");
    return;
  }
  file.value = f;
  selection.sheet_name = "";
  await readFile();
}
async function readFile() {
  await run(async () => {
    if (!selection.term_id) throw new Error("请先选择要导入的目标学期");
    if (!file.value) throw new Error("请选择学校开课安排表");
    doc.value = undefined;
    step.value = 0;
    parseErrors.value = [];
    invalidate();
    const r = await matrixRead(
      file.value,
      selection.term_id,
      selection.org_id,
      selection.sheet_name,
    );
    choices.value = r.data.choices;
    sheetNames.value = r.data.sheet_names;
    selection.sheet_name = r.data.sheet_name;
    parseErrors.value = r.data.errors;
    if (
      !parseErrors.value.length &&
      !r.data.classes.some((row: MatrixRecord) => row.cells.length)
    )
      parseErrors.value = [
        {
          sheet_name: r.data.sheet_name,
          row: 0,
          column: 0,
          message:
            "表格尚未填写周课时，请在班级与课程交叉的单元格填写后重新上传",
        },
      ];
    errorPage.value = 1;
    if (parseErrors.value.length) return;
    if (!r.data.classes.length) throw new Error("没有可处理的班级数据");
    doc.value = {
      org_id: selection.org_id,
      term_id: selection.term_id,
      file_name: r.data.file_name,
      sheet_name: r.data.sheet_name,
      file_digest: r.data.file_digest,
      classes: r.data.classes,
      update_mode_key: "merge",
      sync_capabilities: false,
      expected_revision: "",
    };
    errorPage.value = 1;
    step.value = 1;
    invalidate();
  });
}
async function inheritAssignments() {
  await run(async () => {
    if (!doc.value) return;
    const result = (await matrixPost("/inherit", doc.value)).data;
    doc.value = result.document;
    invalidate();
    ElMessage.info(
      `沿用${result.source_term_name}：已填入${result.applied_count}项，仍待分配${result.pending_count}项`,
    );
  });
}
async function check() {
  await run(async () => {
    if (!doc.value) return;
    const r = await matrixPost("/review", doc.value);
    review.value = r.data;
    doc.value.expected_revision = r.data.revision;
    changePage.value = 1;
    errorPage.value = 1;
    step.value = 2;
  });
}
async function submit() {
  await run(async () => {
    if (!doc.value || !review.value || review.value.errors.length) return;
    const s = review.value.summary;
    await ElMessageBox.confirm(
      `新增${s.create}项，修改${s.update}项，停开${s.stop}项。${review.value.draft_count ? `${review.value.draft_count}项将保存为草稿，暂不参加自动排课。` : ""}确认保存到所选学期？`,
      "确认开课安排",
      { type: s.stop ? "warning" : "info" },
    );
    result.value = (await matrixPost("/commit", doc.value)).data;
    ElMessage.success("开课安排已保存");
  });
}
function openTeachingAssignment() {
  router.push({
    name: "EduOfferingMatrixImport",
    query: {
      mode: "teachers",
      ...(selection.term_id ? { term_id: selection.term_id } : {}),
    },
  });
}
async function reset() {
  await ElMessageBox.confirm(
    "离开当前核对内容，重新选择学期或文件？尚未保存的内容不会写入开课计划。",
    "重新导入",
  );
  doc.value = undefined;
  review.value = undefined;
  result.value = undefined;
  parseErrors.value = [];
  selection.sheet_name = "";
  step.value = 0;
}
function continueTerm() {
  doc.value = undefined;
  review.value = undefined;
  result.value = undefined;
  step.value = 0;
  selection.term_id = "";
  selection.sheet_name = "";
}
function back() {
  router.push({
    name: "EduCourseOfferings",
  });
}
async function download() {
  await run(async () => {
    if (!selection.term_id) throw new Error("请先选择目标学期");
    await matrixTemplate(selection.term_id, selection.org_id);
  });
}
const reversal = ref<MatrixRecord>();
const reversalOpen = ref(false);
async function previewReversal(row: MatrixRecord) {
  await run(async () => {
    reversal.value = (
      await matrixGet(`/history/${row.id}/reversal`, {
        org_id: selection.org_id,
      })
    ).data;
    reversalOpen.value = true;
  });
}
async function reverseImport() {
  await run(async () => {
    if (!reversal.value?.can_reverse) return;
    await matrixPost(`/history/${reversal.value.import_id}/reverse`, {
      org_id: selection.org_id,
      expected_revision: reversal.value.revision,
    });
    ElMessage.success("本次导入已撤销，导入记录保留");
    reversalOpen.value = false;
    doc.value = undefined;
    review.value = undefined;
    result.value = undefined;
    step.value = 0;
    await loadOptions();
    await historyLoad();
  });
}
async function showHistory() {
  historyPage.value = 1;
  historyOpen.value = true;
  await historyLoad();
}
async function historyLoad() {
  try {
    const r = await matrixGet("/history", {
      org_id: selection.org_id || undefined,
      term_id: selection.term_id || undefined,
      page: historyPage.value,
      page_size: 20,
    });
    historyRows.value = r.data.rows;
    historyTotal.value = r.data.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  }
}
const actionNames: Record<string, string> = {
  create: "新增",
  update: "修改",
  stop: "停开",
  unchanged: "不变",
};
const directionName = (item: MatrixRecord) =>
  item.target_scope_code === "whole_class"
    ? "整班"
    : choices.value.groups.find((g) => g.id === item.class_major_id)?.name ||
      "方向待选择";
function errorPosition(error: MatrixRecord) {
  let column = Number(error.column || 0),
    label = "";
  while (column > 0) {
    column--;
    label = String.fromCharCode(65 + (column % 26)) + label;
    column = Math.floor(column / 26);
  }
  return error.row
    ? `${label || "第"}${error.row}${label ? "" : "行"}`
    : label || "表头";
}
onMounted(async () => {
  if (route.query.mode === "teachers") return;
  await run(async () => {
    const r = await getEduOptions("courseOffering");
    schools.value = r.data.ownershipOrganization || [];
    await loadOptions();
    if (route.query.mode === "history") await showHistory();
  });
});
</script>
<template>
  <div class="offering-matrix-workspace">
    <TeachingAssignment v-if="route.query.mode === 'teachers'" />
    <div v-else class="matrix-page">
      <header class="page-header">
        <div>
          <h2>学校开课安排</h2>
          <p>
            每次导入一个学期。班级名称中的“＋”完整保留，专业课程可按班内方向安排。
          </p>
        </div>
        <el-button @click="back">返回开课计划</el-button>
      </header>
      <el-card shadow="never"
        ><el-steps :active="step" simple
          ><el-step title="选择学期与表格" /><el-step
            title="安排任课教师" /><el-step title="核对更新并保存"
        /></el-steps>
        <el-form inline class="erp-query-form selection-form"
          ><el-form-item label="学校／校区"
            ><el-select
              v-model="selection.org_id"
              filterable
              :disabled="!!doc"
              style="width: 230px"
              @change="organizationChanged"
              ><el-option
                v-for="s in schools"
                :key="s.value"
                :value="s.value"
                :label="s.label" /></el-select></el-form-item
          ><el-form-item label="目标学期" required
            ><el-select
              v-model="selection.term_id"
              filterable
              :disabled="!!doc"
              placeholder="请选择本次更新的学期"
              style="width: 240px"
              ><el-option
                v-for="t in choices.terms"
                :key="t.id"
                :value="t.id"
                :label="t.name" /></el-select></el-form-item
          ><el-form-item v-if="file && sheetNames.length > 1" label="工作表"
            ><el-select
              v-model="selection.sheet_name"
              style="width: 200px"
              :disabled="busy"
              @change="readFile"
              ><el-option
                v-for="s in sheetNames"
                :key="s"
                :value="s"
                :label="s" /></el-select></el-form-item
          ><el-form-item v-if="doc"
            ><el-button @click="run(reset)"
              >更换学期或文件</el-button
            ></el-form-item
          ><el-form-item
            ><el-button @click="showHistory">导入记录</el-button></el-form-item
          ></el-form
        >
        <template v-if="step === 0"
          ><div class="upload-panel">
            <h3>导入学校现有的横向开课表</h3>
            <p>每行一个班级，每列一门具体课程，单元格填写周课时。</p>
            <input
              ref="input"
              type="file"
              accept=".xls,.xlsx"
              hidden
              @change="pick"
            />
            <div class="upload-actions">
              <ActionButton
                intent="import"
                :disabled="!selection.term_id"
                :loading="busy"
                @click="input?.click()"
                >选择开课安排表</ActionButton
              ><ActionButton
                intent="download"
                :disabled="!selection.term_id"
                @click="download"
                >下载本校空白模板</ActionButton
              >
            </div>
            <span v-if="file" class="file-name">{{ file.name }}</span
            ><el-button
              v-if="file"
              :disabled="!selection.term_id"
              @click="readFile"
              >按所选学期重新读取</el-button
            >
          </div>
          <div class="existing-panel">
            <span>已有开课计划，需要安排教师？</span
            ><el-button
              type="primary"
              plain
              :disabled="!selection.term_id"
              @click="openTeachingAssignment"
              >打开学期任课分工</el-button
            >
          </div></template
        >
        <div v-if="parseErrors.length" class="error-panel">
          <h3>表格中有{{ parseErrors.length }}处需要修改</h3>
          <el-table
            :data="parseErrors.slice((errorPage - 1) * 20, errorPage * 20)"
            ><el-table-column
              prop="sheet_name"
              label="工作表"
              min-width="140" /><el-table-column label="位置" width="100"
              ><template #default="{ row }">{{
                errorPosition(row)
              }}</template></el-table-column
            ><el-table-column prop="message" label="原因" /></el-table
          ><ListPagination
            v-model:current-page="errorPage"
            :page-size="20"
            :total="parseErrors.length"
            layout="total, prev, pager, next"
          />
        </div>
        <template v-if="doc && step > 0">
          <div class="document-line">
            <strong>{{ doc.file_name }}</strong
            ><span
              >{{ doc.classes.length }}个班级 ·
              {{ flat.length }}个课程单元格</span
            >
          </div>
          <template v-if="step === 1">
            <div class="batch-bar">
              <el-button :loading="busy" @click="inheritAssignments"
                >沿用上学期分工</el-button
              >
              <el-checkbox
                v-if="hasPerms('education:create')"
                v-model="doc.sync_capabilities"
                @change="invalidate"
                >同步补充所选教师的课程授课能力</el-checkbox
              >
            </div>
            <CourseAssignmentBoard
              :document="doc"
              :choices="choices"
              :can-edit-scope="true"
              @change="invalidate"
            />
            <div class="erp-form-actions">
              <el-button @click="run(reset)">重新选择文件</el-button
              ><el-button type="primary" :loading="busy" @click="check"
                >核对更新差异</el-button
              >
            </div>
          </template>
          <template v-if="step === 2 && review"
            ><el-result
              v-if="result"
              icon="success"
              title="本学期开课安排已保存"
              :sub-title="`新增${result.created}项，修改${result.updated}项，停开${result.stopped}项；${result.draft_count}项为待完善草稿。`"
              ><template #extra
                ><el-button @click="continueTerm"
                  >继续为其他学期导入同一表</el-button
                ><el-button @click="back">返回开课计划</el-button>
                <el-button type="primary" @click="openTeachingAssignment"
                  >学期任课分工</el-button
                >
              </template></el-result
            >
            <template v-else
              ><div class="update-mode">
                <strong>再次导入如何更新</strong
                ><el-radio-group v-model="doc.update_mode_key" @change="check"
                  ><el-radio value="merge">新增与更新</el-radio
                  ><el-radio value="replace_imported"
                    >覆盖本表班级的既有导入安排</el-radio
                  ></el-radio-group
                >
                <p>
                  {{
                    doc.update_mode_key === "merge"
                      ? "空白保留已有安排；填写0的课程停开。"
                      : "本表未再出现的、以前通过本导入维护的课程将列入停开；其他学期和未出现在表中的班级保留。"
                  }}
                </p>
              </div>
              <div class="change-counts">
                <div v-for="(name, key) in actionNames" :key="key">
                  <span>{{ name }}</span
                  ><strong>{{ review.summary[key] }}</strong>
                </div>
                <div>
                  <span>待完善草稿</span
                  ><strong>{{ review.draft_count }}</strong>
                </div>
              </div>
              <el-alert
                v-if="review.missing_capabilities"
                :title="`确认时将补充${review.missing_capabilities}条教师授课能力关联`"
                type="info"
                :closable="false"
              />
              <div v-if="review.errors.length" class="error-panel">
                <h3>{{ review.errors.length }}处需要处理</h3>
                <el-table
                  :data="
                    review.errors.slice((errorPage - 1) * 20, errorPage * 20)
                  "
                  ><el-table-column
                    prop="row"
                    label="原表行"
                    width="90" /><el-table-column
                    prop="message"
                    label="原因" /></el-table
                ><ListPagination
                  v-model:current-page="errorPage"
                  :page-size="20"
                  :total="review.errors.length"
                  layout="total, prev, pager, next"
                />
              </div>
              <div class="erp-list-panel">
                <el-table
                  :data="
                    review.operations.slice(
                      (changePage - 1) * 20,
                      changePage * 20,
                    )
                  "
                  ><el-table-column label="结果" width="85"
                    ><template #default="{ row }"
                      ><el-tag
                        :type="
                          row.action === 'stop'
                            ? 'danger'
                            : row.action === 'unchanged'
                              ? 'info'
                              : 'primary'
                        "
                        >{{ actionNames[row.action] }}</el-tag
                      ></template
                    ></el-table-column
                  ><el-table-column
                    prop="class_name"
                    label="班级"
                    min-width="160"
                  /><el-table-column
                    prop="course_name"
                    label="课程"
                    min-width="140"
                  /><el-table-column label="授课对象" min-width="120"
                    ><template #default="{ row }">{{
                      directionName(row)
                    }}</template></el-table-column
                  ><el-table-column label="周课时变化" width="125"
                    ><template #default="{ row }"
                      >{{ row.previous_weekly_periods ?? "—" }} →
                      {{ row.weekly_periods }}</template
                    ></el-table-column
                  ><el-table-column label="任课教师" min-width="120"
                    ><template #default="{ row }">{{
                      row.teacher_name || "待安排"
                    }}</template></el-table-column
                  ><el-table-column label="固定教室／场地" min-width="160"
                    ><template #default="{ row }">{{
                      row.fixed_room_name ||
                      (row.action === "stop" ? "—" : "按课程场地要求安排")
                    }}</template></el-table-column
                  ><el-table-column label="保存状态／需关注" min-width="250"
                    ><template #default="{ row }"
                      ><el-tag
                        v-if="row.weekly_periods > 0"
                        :type="
                          row.status_code === 'ready' ? 'success' : 'warning'
                        "
                        >{{
                          row.status_code === "ready" ? "可排课" : "草稿"
                        }}</el-tag
                      >
                      <div
                        v-for="w in row.warnings"
                        :key="w"
                        class="warning-line"
                      >
                        {{ w }}
                      </div></template
                    ></el-table-column
                  ></el-table
                ><ListPagination
                  v-model:current-page="changePage"
                  :page-size="20"
                  :total="review.operations.length"
                  layout="total, prev, pager, next"
                />
              </div>
              <div class="erp-form-actions">
                <el-button @click="step = 1">返回调整</el-button
                ><el-button
                  type="primary"
                  :loading="busy"
                  :disabled="!!review.errors.length"
                  @click="submit"
                  >确认保存本学期安排</el-button
                >
              </div></template
            ></template
          >
        </template>
      </el-card>
      <el-dialog
        v-model="reversalOpen"
        title="核对撤销内容"
        width="min(820px,94vw)"
        append-to-body
      >
        <template v-if="reversal">
          <h3>{{ reversal.file_name }}</h3>
          <div class="reversal-summary">
            <span
              >移除新增计划 <b>{{ reversal.summary.removed }}</b></span
            ><span
              >恢复原有安排 <b>{{ reversal.summary.restored }}</b></span
            ><span
              >保持不变 <b>{{ reversal.summary.unchanged }}</b></span
            >
          </div>
          <el-alert
            v-if="!reversal.can_reverse"
            title="暂时不能撤销"
            type="warning"
            :closable="false"
            ><ul>
              <li v-for="reason in reversal.blocked_reasons" :key="reason">
                {{ reason }}
              </li>
            </ul></el-alert
          >
          <el-table :data="reversal.details" max-height="380"
            ><el-table-column
              prop="class_name"
              label="班级"
              min-width="150" /><el-table-column
              prop="course_name"
              label="课程"
              min-width="150" /><el-table-column
              prop="action"
              label="撤销后"
              min-width="150" /><el-table-column
              prop="weekly_periods"
              label="当前周课时"
              width="110" /><el-table-column
              prop="restored_periods"
              label="恢复周课时"
              width="110"
          /></el-table>
          <p class="reversal-note">同步建立的教师授课能力和排课配置保留。</p>
        </template>
        <template #footer
          ><div class="erp-form-actions">
            <el-button @click="reversalOpen = false">取消</el-button
            ><el-button
              v-if="reversal?.can_reverse"
              type="danger"
              :loading="busy"
              @click="reverseImport"
              >确认撤销</el-button
            >
          </div></template
        >
      </el-dialog>
      <el-dialog
        v-model="historyOpen"
        title="开课安排导入记录"
        width="min(1000px,96vw)"
        ><div class="erp-list-panel">
          <el-table :data="historyRows"
            ><el-table-column
              prop="term_name"
              label="学期"
              min-width="160"
            /><el-table-column
              prop="file_name"
              label="文件"
              min-width="200"
            /><el-table-column
              prop="sheet_name"
              label="工作表"
              min-width="120"
            /><el-table-column
              prop="created"
              label="新增"
              width="70"
            /><el-table-column
              prop="updated"
              label="修改"
              width="70"
            /><el-table-column
              prop="stopped"
              label="停开"
              width="70"
            /><el-table-column prop="unchanged" label="不变" width="70" />
            <el-table-column label="状态" width="90"
              ><template #default="{ row }"
                ><el-tag :type="row.reverted_at ? 'info' : 'success'">{{
                  row.reverted_at ? "已撤销" : "已导入"
                }}</el-tag></template
              ></el-table-column
            >
            <el-table-column label="导入时间" width="160"
              ><template #default="{ row }">{{
                dayjs(row.created_at).format("YYYY-MM-DD HH:mm")
              }}</template></el-table-column
            >
            <el-table-column label="操作" width="130" fixed="right"
              ><template #default="{ row }"
                ><el-button
                  v-if="!row.reverted_at"
                  link
                  type="danger"
                  :loading="busy"
                  @click="previewReversal(row)"
                  >撤销本次导入</el-button
                ><span v-else>—</span></template
              ></el-table-column
            > </el-table
          ><ListPagination
            v-model:current-page="historyPage"
            :page-size="20"
            :total="historyTotal"
            layout="total, prev, pager, next"
            @current-change="historyLoad"
          /></div
      ></el-dialog>
    </div>
  </div>
</template>
<style scoped>
.reversal-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  padding: 20px 0;
}
.reversal-summary b {
  font-size: 20px;
  margin-left: 8px;
}
.reversal-note {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  margin-top: 16px;
}
.matrix-page {
  padding: 20px;
}
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 20px;
  margin-bottom: 22px;
}
.page-header h2 {
  margin: 0;
}
.page-header p,
.upload-panel p {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.7;
}
.selection-form {
  margin-top: 24px;
}
.upload-panel {
  border: 1px dashed var(--el-border-color);
  border-radius: 12px;
  padding: 40px 24px;
  text-align: center;
  background: var(--el-fill-color-extra-light);
}
.upload-panel h3 {
  margin: 0;
}
.upload-actions {
  display: flex;
  justify-content: center;
  gap: 12px;
  flex-wrap: wrap;
  margin: 24px 0 14px;
}
.file-name {
  font-size: 13px;
  color: var(--el-text-color-regular);
  margin-right: 14px;
}
.existing-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20px 0 0;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}
.document-line {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  margin-bottom: 22px;
  padding: 16px 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-extra-light);
}
.document-line > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
section {
  margin-bottom: 28px;
}
section h3 {
  font-size: 16px;
  margin: 0 0 16px;
}
.error-panel {
  border: 1px solid var(--el-color-danger-light-7);
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 20px;
  background: var(--el-color-danger-light-9);
}
.error-panel h3 {
  margin: 0 0 12px;
  color: var(--el-color-danger);
  font-size: 15px;
}
.batch-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin-bottom: 20px;
  justify-content: space-between;
}
.load-panel {
  margin-top: 22px;
}
.load-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
}
.load-cards > div {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 7px;
  padding: 12px;
  display: flex;
  justify-content: space-between;
  gap: 12px;
}
.load-cards .over {
  color: var(--el-color-danger);
  border-color: var(--el-color-danger-light-7);
}
.update-mode {
  padding: 18px;
  background: var(--el-fill-color-light);
  border-radius: 9px;
  margin-bottom: 20px;
}
.update-mode > strong {
  display: block;
  margin-bottom: 10px;
}
.update-mode p {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 0;
}
.change-counts {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}
.change-counts > div {
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.change-counts span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.change-counts strong {
  font-size: 25px;
}
.warning-line {
  font-size: 12px;
  color: var(--el-color-warning);
  line-height: 1.8;
}
.el-alert {
  margin-bottom: 20px;
}
@media (max-width: 850px) {
  .change-counts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .page-header {
    flex-wrap: wrap;
  }
}
</style>
