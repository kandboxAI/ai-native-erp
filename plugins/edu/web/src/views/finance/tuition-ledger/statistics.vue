<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import ListPagination from "@/components/ListPagination/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { ledgerGet, money, type LedgerRow } from "../../../api/eduFeeLedger";
defineOptions({ name: "EduFeeLedgerStatistics" });
const terms = ref<LedgerRow[]>([]),
  classes = ref<LedgerRow[]>([]),
  loading = ref(false),
  error = ref("");
const query = reactive({ term_id: "", grade_key: "", class_id: "" });
const dimension = ref("class"),
  page = ref(1),
  total = ref(0),
  rows = ref<LedgerRow[]>([]),
  summary = ref<LedgerRow>({}),
  grades = ref<LedgerRow[]>([]),
  referenceYear = ref("");
const gradeOptions = [
  { value: "1", label: "1年级" },
  { value: "2", label: "2年级" },
  { value: "3", label: "3年级" },
  { value: "senior", label: "四年级及以上" },
  { value: "future", label: "尚未入学" },
  { value: "unknown", label: "年级未确定" },
];
const params = () => ({
  term_id: query.term_id || undefined,
  grade_key: query.grade_key || undefined,
  class_id: query.class_id || undefined,
});
const appliedQuery = ref<Record<string, unknown>>({});
let request = 0;
async function load() {
  const id = ++request;
  loading.value = true;
  error.value = "";
  try {
    const filters = params();
    const r = await ledgerGet("/statistics", {
      ...filters,
      dimension: dimension.value,
      page: page.value,
      page_size: 20,
    });
    if (id !== request) return;
    appliedQuery.value = filters;
    rows.value = r.data.rows;
    total.value = r.data.total;
    summary.value = r.data.summary;
    grades.value = r.data.grades;
    referenceYear.value = r.data.reference_year;
  } catch (e) {
    if (id === request) {
      error.value = getHttpErrorMessage(e);
      rows.value = [];
      summary.value = {};
      grades.value = [];
      total.value = 0;
    }
  } finally {
    if (id === request) loading.value = false;
  }
}
function search() {
  page.value = 1;
  load();
}
function reset() {
  Object.assign(query, { term_id: "", grade_key: "", class_id: "" });
  search();
}
const cards = computed(() => [
  { key: "initial_due", label: "应缴学费", color: "blue" },
  { key: "paid", label: "当前已缴", color: "green" },
  { key: "arrears", label: "当前欠费", color: "orange" },
  { key: "work_study", label: "其中勤工俭学欠费", color: "purple" },
]);
const percentage = (value: unknown, total: unknown) =>
  Number(total) > 0
    ? Math.max(0, Math.min(100, (Number(value) * 100) / Number(total)))
    : 0;
const rate = (v: unknown) => `${Number(v || 0).toFixed(1)}%`;
const detailOpen = ref(false),
  detailLoading = ref(false),
  detailRows = ref<LedgerRow[]>([]),
  detailTotal = ref(0),
  detailPage = ref(1),
  detailTitle = ref(""),
  detailKeyword = ref(""),
  detailOwing = ref(false),
  detailSummary = ref<LedgerRow>({});
let detailFilter: Record<string, unknown> = {};
let detailRequest = 0;
async function loadDetails() {
  const id = ++detailRequest;
  detailLoading.value = true;
  try {
    const r = await ledgerGet("/statistics", {
      ...detailFilter,
      dimension: "student",
      owing_only: detailOwing.value,
      keyword: detailKeyword.value,
      page: detailPage.value,
      page_size: 20,
    });
    if (id !== detailRequest) return;
    detailRows.value = r.data.rows;
    detailTotal.value = r.data.total;
    detailSummary.value = r.data.summary;
  } catch (e) {
    if (id === detailRequest) {
      detailRows.value = [];
      detailTotal.value = 0;
      detailSummary.value = {};
      ElMessage.error(getHttpErrorMessage(e));
    }
  } finally {
    if (id === detailRequest) detailLoading.value = false;
  }
}
function detailSearch() {
  detailPage.value = 1;
  loadDetails();
}
function openDetail(row?: LedgerRow, owing = false) {
  detailFilter = { ...appliedQuery.value };
  if (row) {
    if (dimension.value === "grade") detailFilter.grade_key = row.grade_key;
    else if (dimension.value === "class")
      detailFilter.class_key = row.class_key;
  }
  detailTitle.value = (row?.label || "当前范围") + " · 学生缴费明细";
  detailKeyword.value = "";
  detailOwing.value = owing;
  detailRows.value = [];
  detailSummary.value = {};
  detailPage.value = 1;
  detailOpen.value = true;
  loadDetails();
}
onMounted(async () => {
  try {
    const r = await ledgerGet("/options");
    terms.value = r.data.terms;
    classes.value = r.data.classes;
    await load();
  } catch (e) {
    error.value = getHttpErrorMessage(e);
  }
});
</script>
<template>
  <div class="fee-statistics">
    <header class="page-header">
      <h2>学费缴费统计</h2>
      <span>金额单位：元</span>
    </header>
    <el-card shadow="never">
      <el-form inline class="erp-query-form" @submit.prevent="search">
        <el-form-item label="学期"
          ><el-select
            v-model="query.term_id"
            clearable
            filterable
            placeholder="全部学期"
            style="width: 220px"
            ><el-option
              v-for="t in terms"
              :key="t.id"
              :value="t.id"
              :label="t.name" /></el-select
        ></el-form-item>
        <el-form-item label="年级"
          ><el-select
            v-model="query.grade_key"
            clearable
            placeholder="全部年级"
            style="width: 170px"
            ><el-option
              v-for="g in gradeOptions"
              :key="g.value"
              :value="g.value"
              :label="g.label" /></el-select
        ></el-form-item>
        <el-form-item label="班级"
          ><el-select
            v-model="query.class_id"
            clearable
            filterable
            placeholder="全部班级"
            style="width: 210px"
            ><el-option
              v-for="c in classes"
              :key="c.id"
              :value="c.id"
              :label="c.name" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-button type="primary" native-type="submit" :loading="loading"
            >查询</el-button
          ><el-button @click="reset">重置</el-button></el-form-item
        >
      </el-form>
      <el-alert
        v-if="error"
        :title="error"
        type="error"
        :closable="false"
        show-icon
      />
      <div v-else v-loading="loading">
        <div class="scope-line">
          <strong>{{
            appliedQuery.term_id
              ? terms.find((t) => t.id === appliedQuery.term_id)?.name
              : "全部学期"
          }}</strong
          ><span>年级按 {{ referenceYear }} 学年计算</span>
        </div>
        <div class="amount-cards">
          <div
            v-for="c in cards"
            :key="c.key"
            class="amount-card"
            :class="c.color"
          >
            <span>{{ c.label }}</span
            ><strong>{{ money(summary[c.key]) }}</strong
            ><small v-if="c.key === 'work_study'">已包含在当前欠费中</small>
          </div>
        </div>
        <div class="collection-summary">
          <div class="rate">
            <span>金额收缴率</span
            ><strong>{{ rate(summary.collect_rate) }}</strong
            ><el-progress
              :percentage="Number(summary.collect_rate || 0)"
              :show-text="false"
              :stroke-width="10"
              color="#20a578"
            />
          </div>
          <div class="count">
            <span>收费学生</span
            ><el-button link type="primary" @click="openDetail()"
              >{{ summary.student_count || 0 }}<small>人</small></el-button
            >
          </div>
          <div class="count">
            <span>已结清</span
            ><strong>{{ summary.settled_count || 0 }}<small>人</small></strong>
          </div>
          <div class="count">
            <span>欠费学生</span
            ><el-button link type="warning" @click="openDetail(undefined, true)"
              >{{ summary.owing_count || 0 }}<small>人</small></el-button
            >
          </div>
          <div class="count">
            <span>其中勤工俭学欠费学生</span
            ><strong
              >{{ summary.work_study_count || 0 }}<small>人</small></strong
            >
          </div>
        </div>
        <section class="grade-panel">
          <div class="section-heading">
            <h3>各年级缴费情况</h3>
            <div class="legend">
              <span class="paid">已缴</span
              ><span class="ordinary">普通欠费</span
              ><span class="deferred">勤工俭学欠费</span>
            </div>
          </div>
          <el-empty
            v-if="!grades.length"
            description="暂无学费账单"
            :image-size="70"
          />
          <div v-for="g in grades" :key="g.key" class="grade-row">
            <div class="grade-label">
              <strong>{{ g.label }}</strong
              ><span>{{ g.student_count }}人 · {{ g.owing_count }}人欠费</span>
            </div>
            <div class="grade-bar-area">
              <div class="stack-bar">
                <i
                  class="paid"
                  :style="{ width: percentage(g.paid, g.initial_due) + '%' }"
                /><i
                  class="ordinary"
                  :style="{
                    width: percentage(g.ordinary_arrears, g.initial_due) + '%',
                  }"
                /><i
                  class="deferred"
                  :style="{
                    width: percentage(g.work_study, g.initial_due) + '%',
                  }"
                />
              </div>
              <div class="grade-amounts">
                <span>已缴 {{ money(g.paid) }}</span
                ><span
                  >欠费 {{ money(g.arrears)
                  }}<em>（勤工俭学 {{ money(g.work_study) }}）</em></span
                >
              </div>
            </div>
            <strong class="grade-rate">{{ rate(g.collect_rate) }}</strong>
          </div>
        </section>
        <div class="section-heading">
          <h3>缴费汇总</h3>
          <el-radio-group v-model="dimension" @change="search"
            ><el-radio-button value="school">学校</el-radio-button
            ><el-radio-button value="grade">年级</el-radio-button
            ><el-radio-button value="class"
              >班级</el-radio-button
            ></el-radio-group
          >
        </div>
        <div
          v-if="summary.source_count || summary.unknown_grade_count"
          class="data-basis"
        >
          <span v-if="summary.source_count"
            >{{ summary.source_count }}名学生按原表班级归集</span
          ><span v-if="summary.unknown_grade_count"
            >{{ summary.unknown_grade_count }}名学生未确定年级，已单独列示</span
          >
        </div>
        <div class="erp-list-panel">
          <el-table
            :data="rows"
            row-key="key"
            empty-text="当前条件下暂无学费账单"
          >
            <el-table-column
              prop="label"
              :label="
                dimension === 'class'
                  ? '班级'
                  : dimension === 'grade'
                    ? '年级'
                    : '学校'
              "
              min-width="180"
              fixed
            />
            <el-table-column
              v-if="dimension === 'class'"
              prop="grade_name"
              label="年级"
              min-width="125"
            />
            <el-table-column
              prop="student_count"
              label="收费人数"
              width="100"
              align="right"
            />
            <el-table-column
              prop="settled_count"
              label="结清人数"
              width="100"
              align="right"
            />
            <el-table-column label="欠费人数" width="100" align="right"
              ><template #default="{ row }"
                ><el-button
                  link
                  type="warning"
                  @click="openDetail(row, true)"
                  >{{ row.owing_count }}</el-button
                ></template
              ></el-table-column
            >
            <el-table-column
              v-for="c in cards"
              :key="c.key"
              :label="c.label"
              min-width="170"
              align="right"
              ><template #default="{ row }"
                ><strong :class="c.color">{{
                  money(row[c.key])
                }}</strong></template
              ></el-table-column
            >
            <el-table-column label="金额收缴率" width="150"
              ><template #default="{ row }"
                ><el-progress
                  :percentage="Number(row.collect_rate)"
                  :stroke-width="6" /></template
            ></el-table-column>
            <el-table-column label="操作" width="120" fixed="right"
              ><template #default="{ row }"
                ><el-button link type="primary" @click="openDetail(row)"
                  >学生明细</el-button
                ></template
              ></el-table-column
            > </el-table
          ><ListPagination
            v-model:current-page="page"
            :page-size="20"
            :total="total"
            layout="total, prev, pager, next"
            @current-change="load"
          />
        </div>
      </div>
    </el-card>
    <el-dialog
      v-model="detailOpen"
      :title="detailTitle"
      width="min(1280px,96vw)"
      destroy-on-close
    >
      <el-form inline class="erp-query-form" @submit.prevent="detailSearch"
        ><el-form-item label="学生"
          ><el-input
            v-model="detailKeyword"
            clearable
            placeholder="姓名或脱敏证件号" /></el-form-item
        ><el-form-item
          ><el-checkbox v-model="detailOwing" @change="detailSearch"
            >只看欠费学生</el-checkbox
          ></el-form-item
        ><el-form-item
          ><el-button type="primary" native-type="submit"
            >查询</el-button
          ></el-form-item
        ></el-form
      >
      <div class="detail-summary">
        <span>{{ detailTotal }}名学生</span
        ><span
          >当前欠费 <strong>{{ money(detailSummary.arrears) }}</strong> 元</span
        ><span
          >其中勤工俭学
          <strong class="purple">{{ money(detailSummary.work_study) }}</strong>
          元</span
        >
      </div>
      <div class="erp-list-panel">
        <el-table
          :data="detailRows"
          v-loading="detailLoading"
          row-key="student_id"
          ><el-table-column
            prop="name"
            label="姓名"
            width="110"
            fixed
          /><el-table-column
            prop="class_name"
            label="班级"
            min-width="170"
          /><el-table-column
            prop="grade_name"
            label="年级"
            width="130"
          /><el-table-column
            v-for="[key, label] in [
              ['initial_due', '应缴学费'],
              ['initial_paid', '初始已缴'],
              ['new_paid', '后续冲抵'],
              ['paid', '当前已缴'],
              ['arrears', '当前欠费'],
              ['work_study', '其中勤工俭学欠费'],
            ]"
            :key="key"
            :label="label"
            min-width="160"
            align="right"
            ><template #default="{ row }">{{
              money(row[key])
            }}</template></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="detailPage"
          :page-size="20"
          :total="detailTotal"
          layout="total, prev, pager, next"
          @current-change="loadDetails"
        />
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="detailOpen = false">关闭</el-button>
        </div></template
      >
    </el-dialog>
  </div>
</template>
<style scoped>
.fee-statistics {
  padding: 20px;
}
.page-header,
.section-heading,
.scope-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.page-header {
  margin-bottom: 24px;
}
.page-header h2,
.section-heading h3 {
  margin: 0;
}
.page-header > span,
.scope-line > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.scope-line {
  margin-bottom: 18px;
}
.amount-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}
.amount-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-extra-light);
}
.amount-card > span {
  font-size: 14px;
  color: var(--el-text-color-regular);
}
.amount-card > strong {
  font-size: clamp(19px, 1.8vw, 28px);
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.amount-card > small {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.green {
  color: #168969;
}
.blue {
  color: var(--el-color-primary);
}
.orange {
  color: #c07819;
}
.purple {
  color: #8660b8;
}
.collection-summary {
  display: flex;
  align-items: center;
  gap: 26px;
  flex-wrap: wrap;
  padding: 22px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.rate {
  min-width: 210px;
  flex: 1;
  max-width: 290px;
}
.rate > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.rate > strong {
  font-size: 25px;
  margin-left: 15px;
}
.rate :deep(.el-progress) {
  margin-top: 10px;
}
.count {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 90px;
}
.count > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.count > strong,
.count :deep(.el-button) {
  font-size: 24px;
  font-weight: 600;
  justify-content: flex-start;
  height: auto;
  padding: 0;
}
.count small {
  font-size: 13px;
  font-weight: 400;
  margin-left: 6px;
  color: var(--el-text-color-secondary);
}
.grade-panel {
  margin: 24px 0 30px;
  padding: 20px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}
.section-heading {
  margin-bottom: 20px;
}
.section-heading h3 {
  font-size: 16px;
}
.legend {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.legend span::before {
  content: "";
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 2px;
  margin-right: 6px;
}
.paid::before,
.stack-bar .paid {
  background: #20a578;
}
.ordinary::before,
.stack-bar .ordinary {
  background: #e7ad50;
}
.deferred::before,
.stack-bar .deferred {
  background: #9472c5;
}
.grade-row {
  display: flex;
  align-items: center;
  gap: 24px;
  margin-top: 20px;
}
.grade-label {
  width: 135px;
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex-shrink: 0;
}
.grade-label > span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.grade-bar-area {
  flex: 1;
  min-width: 0;
}
.stack-bar {
  display: flex;
  height: 14px;
  overflow: hidden;
  border-radius: 6px;
  background: var(--el-fill-color);
}
.stack-bar i {
  display: block;
  height: 100%;
}
.grade-amounts {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-text-color-regular);
}
.grade-amounts em {
  font-style: normal;
  color: #8660b8;
}
.grade-rate {
  width: 65px;
  text-align: right;
  font-size: 17px;
}
.data-basis {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 16px;
}
.detail-summary {
  display: flex;
  gap: 24px;
  flex-wrap: wrap;
  padding: 14px 18px;
  margin-bottom: 20px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  font-size: 13px;
}
@media (max-width: 950px) {
  .amount-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .grade-row {
    gap: 12px;
  }
  .grade-label {
    width: 105px;
  }
  .grade-rate {
    width: 55px;
  }
}
@media (max-width: 600px) {
  .fee-statistics {
    padding: 12px;
  }
  .scope-line,
  .section-heading {
    align-items: flex-start;
    flex-direction: column;
  }
  .grade-row {
    flex-wrap: wrap;
  }
  .grade-label {
    width: 100%;
  }
  .grade-bar-area {
    width: 80%;
  }
  .amount-card {
    padding: 14px;
  }
  .legend {
    gap: 10px;
  }
}
</style>
