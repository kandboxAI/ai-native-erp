<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import ListPagination from "@/components/ListPagination/index.vue";
import { getEduOptions } from "../../../api/education";
import {
  matrixGet,
  matrixPost,
  type MatrixRecord,
} from "../../../api/educationOfferingMatrix";
import CourseAssignmentBoard from "./CourseAssignmentBoard.vue";
import { assignmentRows } from "./assignment";
const route = useRoute(),
  router = useRouter();
const selection = reactive({
  org_id: "",
  term_id: String(route.query.term_id || ""),
});
const busy = ref(false),
  dirty = ref(false),
  schools = ref<MatrixRecord[]>([]),
  choices = ref<MatrixRecord>({ terms: [] }),
  document = ref<MatrixRecord>();
const review = ref<MatrixRecord>(),
  reviewOpen = ref(false),
  page = ref(1),
  error = ref("");
let loaded = { org_id: "", term_id: "" };
const rows = computed(() =>
  document.value ? assignmentRows(document.value, choices.value) : [],
);
const assigned = computed(
  () => rows.value.filter((r) => r.cell.teacher_id).length,
);
const courseCount = computed(
  () => new Set(rows.value.map((r) => r.cell.course_id)).size,
);
const changes = computed(
  () =>
    review.value?.operations.filter(
      (r: MatrixRecord) => r.action !== "unchanged",
    ) || [],
);
async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = getHttpErrorMessage(e);
    ElMessage.error(error.value);
  } finally {
    busy.value = false;
  }
}
function changed() {
  dirty.value = true;
  review.value = undefined;
}
async function allowDiscard() {
  if (!dirty.value) return true;
  try {
    await ElMessageBox.confirm(
      "离开后，尚未保存的任课分工不会保留。",
      "有未保存的分工",
      {
        type: "warning",
        confirmButtonText: "放弃修改",
        cancelButtonText: "继续编辑",
      },
    );
    return true;
  } catch {
    return false;
  }
}
async function load() {
  document.value = undefined;
  const result = await matrixGet("/options", {
    org_id: selection.org_id || undefined,
    term_id: selection.term_id || undefined,
  });
  choices.value = result.data;
  selection.org_id = result.data.org_id;
  if (!selection.term_id)
    selection.term_id =
      result.data.term_id ||
      result.data.terms.find((t: MatrixRecord) => t.is_current)?.id ||
      result.data.terms[0]?.id ||
      "";
  if (selection.term_id) {
    document.value = (await matrixGet("/existing", { ...selection })).data;
  }
  loaded = { ...selection };
  dirty.value = false;
  review.value = undefined;
}
async function switchTerm(orgChanged = false) {
  if (!(await allowDiscard())) {
    Object.assign(selection, loaded);
    return;
  }
  if (orgChanged) selection.term_id = "";
  await run(load);
}
async function inherit() {
  if (!document.value?.classes.length) return;
  await run(async () => {
    const r = (await matrixPost("/inherit", document.value!)).data;
    document.value = r.document;
    if (r.applied_count) changed();
    ElMessage({
      type: r.applied_count ? "success" : "info",
      message: `沿用${r.source_term_name}：已填入${r.applied_count}项，仍待分配${r.pending_count}项；已安排的教师保持不变。`,
    });
  });
}
async function check() {
  if (!document.value?.classes.length) return;
  await run(async () => {
    const r = await matrixPost("/review", document.value!);
    review.value = r.data;
    document.value!.expected_revision = r.data.revision;
    page.value = 1;
    reviewOpen.value = true;
  });
}
async function save() {
  if (!review.value || review.value.errors.length || !document.value) return;
  await run(async () => {
    const r = (await matrixPost("/commit", document.value!)).data;
    dirty.value = false;
    reviewOpen.value = false;
    ElMessage.success(`分工已保存，${r.draft_count}项仍为待完善草稿`);
    await load();
  });
}
onBeforeRouteLeave(async () => allowDiscard());
onMounted(() =>
  run(async () => {
    schools.value =
      (await getEduOptions("courseOffering")).data.ownershipOrganization || [];
    await load();
  }),
);
const actionNames: Record<string, string> = {
  create: "新增",
  update: "调整",
  stop: "停开",
};
</script>
<template>
  <div class="teaching-assignment" v-loading="busy">
    <header class="assignment-header">
      <h2>学期任课分工</h2>
      <el-button @click="router.push({ name: 'EduCourseOfferings' })"
        >返回开课计划</el-button
      >
    </header>
    <el-card shadow="never">
      <el-form inline class="erp-query-form">
        <el-form-item label="学校／校区"
          ><el-select
            v-model="selection.org_id"
            filterable
            :disabled="busy"
            style="width: 230px"
            @change="switchTerm(true)"
            ><el-option
              v-for="s in schools"
              :key="s.value"
              :value="s.value"
              :label="s.label" /></el-select
        ></el-form-item>
        <el-form-item label="学期"
          ><el-select
            v-model="selection.term_id"
            filterable
            :disabled="busy"
            style="width: 240px"
            @change="switchTerm()"
            ><el-option
              v-for="t in choices.terms"
              :key="t.id"
              :value="t.id"
              :label="t.name" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-button :disabled="!rows.length || busy" @click="inherit"
            >沿用上学期分工</el-button
          ></el-form-item
        >
        <el-form-item
          ><el-tag v-if="dirty" type="warning">有未保存的修改</el-tag
          ><el-tag v-else type="info">已保存的分工</el-tag></el-form-item
        >
      </el-form>
      <el-alert
        v-if="error"
        :title="error"
        type="error"
        :closable="false"
        class="error-alert"
      />
      <template v-if="document && rows.length">
        <div class="assignment-totals">
          <div>
            <span>开设课程</span
            ><strong>{{ courseCount }}<small>门</small></strong>
          </div>
          <div>
            <span>已安排教师</span
            ><strong>{{ assigned }}<small>项</small></strong>
          </div>
          <div :class="{ pending: rows.length > assigned }">
            <span>待分配</span
            ><strong>{{ rows.length - assigned }}<small>项</small></strong>
          </div>
        </div>
        <CourseAssignmentBoard
          :document="document"
          :choices="choices"
          @change="changed"
        />
        <footer class="erp-form-actions">
          <div class="erp-form-actions__secondary">
            <el-checkbox
              v-if="hasPerms('education:create')"
              v-model="document.sync_capabilities"
              @change="changed"
              >同步补充所选教师的课程授课能力</el-checkbox
            >
          </div>
          <div class="erp-form-actions__primary">
            <el-button :disabled="busy" type="primary" @click="check"
              >核对并保存分工</el-button
            >
          </div>
        </footer>
      </template>
      <el-empty
        v-else-if="!busy"
        :description="
          selection.term_id
            ? '本学期暂无可分工的线下开课计划，请先导入开课安排'
            : '请先选择学期'
        "
      />
    </el-card>
    <el-dialog
      v-model="reviewOpen"
      title="核对任课分工"
      width="min(1000px,94vw)"
      append-to-body
      :close-on-click-modal="false"
    >
      <template v-if="review">
        <div class="review-summary">
          <strong>本次调整 {{ changes.length }}项</strong
          ><span>待完善草稿 {{ review.draft_count }}项</span
          ><span v-if="review.missing_capabilities"
            >将补充 {{ review.missing_capabilities }}条授课能力</span
          >
        </div>
        <el-alert
          v-if="review.errors.length"
          type="error"
          :closable="false"
          :title="`${review.errors.length}处问题需处理，尚未保存`"
        />
        <el-table
          v-if="review.errors.length"
          :data="review.errors"
          max-height="200"
          ><el-table-column prop="message" label="需处理的问题"
        /></el-table>
        <div class="erp-list-panel">
          <el-table :data="changes.slice((page - 1) * 10, page * 10)"
            ><el-table-column label="变更" width="75"
              ><template #default="{ row }">{{
                actionNames[row.action]
              }}</template></el-table-column
            ><el-table-column
              prop="course_name"
              label="课程"
              min-width="130"
            /><el-table-column
              prop="class_name"
              label="班级"
              min-width="150"
            /><el-table-column label="任课教师" min-width="120"
              ><template #default="{ row }">{{
                row.teacher_name || "待分配"
              }}</template></el-table-column
            ><el-table-column label="状态及需关注" min-width="230"
              ><template #default="{ row }"
                ><el-tag
                  :type="row.status_code === 'ready' ? 'success' : 'warning'"
                  >{{ row.status_code === "ready" ? "可排课" : "草稿" }}</el-tag
                >
                <p v-for="w in row.warnings" :key="w" class="review-warning">
                  {{ w }}
                </p></template
              ></el-table-column
            ></el-table
          ><ListPagination
            v-model:current-page="page"
            :total="changes.length"
            :page-size="10"
            layout="total,prev,pager,next"
          />
        </div>
      </template>
      <template #footer
        ><div class="erp-form-actions">
          <el-button :disabled="busy" @click="reviewOpen = false"
            >返回调整</el-button
          ><el-button
            type="primary"
            :loading="busy"
            :disabled="!review || !!review.errors.length"
            @click="save"
            >确认保存分工</el-button
          >
        </div></template
      >
    </el-dialog>
  </div>
</template>
<style scoped>
.teaching-assignment {
  padding: 20px;
}
.assignment-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 22px;
}
.assignment-header h2 {
  margin: 0;
}
.assignment-totals {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  margin-bottom: 24px;
}
.assignment-totals > div {
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-extra-light);
  border-radius: 9px;
  padding: 16px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.assignment-totals span {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.assignment-totals strong {
  font-size: 25px;
}
.assignment-totals small {
  font-size: 12px;
  margin-left: 8px;
  font-weight: normal;
}
.assignment-totals .pending strong {
  color: var(--el-color-warning);
}
.error-alert {
  margin-bottom: 20px;
}
.review-summary {
  display: flex;
  gap: 24px;
  flex-wrap: wrap;
  padding: 16px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  margin-bottom: 20px;
}
.review-warning {
  color: var(--el-color-warning);
  font-size: 12px;
  line-height: 1.6;
  margin: 5px 0;
}
.el-alert + .el-table {
  margin: 14px 0 20px;
}
@media (max-width: 700px) {
  .assignment-totals {
    grid-template-columns: 1fr;
  }
}
</style>
