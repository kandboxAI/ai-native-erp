<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox } from "element-plus";
import { CircleCheck, EditPen, Plus } from "@element-plus/icons-vue";
import { message } from "@/utils/message";
import {
  calculateEvaluationScore,
  calculateResearchPoints,
  calculateTrainingHours,
  teacherBusinessRecords,
  teacherRules,
  type TeacherRule,
  type TeacherRuleKey
} from "@plugins/edu/web/src/views/education/teacher-config/mock";

defineOptions({ name: "EduTeacherRules" });

type PageConfig = {
  key: TeacherRuleKey;
  title: string;
  description: string;
  action: string;
  categoryLabel: string;
  standardLabel: string;
  cycleLabel: string;
  tip: string;
};

const route = useRoute();
const pageMap: Record<string, PageConfig> = {
  EduTeacherLessonPlanConfig: {
    key: "lesson",
    title: "备课模板配置",
    description: "统一教案结构、备课周期、审核流程与成果材料要求。",
    action: "新增备课模板",
    categoryLabel: "模板类型",
    standardLabel: "模板结构与审核要求",
    cycleLabel: "备课周期",
    tip: "启用后的模板用于备课任务创建和完成率统计。"
  },
  EduTeacherEvaluationConfig: {
    key: "evaluation",
    title: "听评课方案配置",
    description: "定义评价角色、评分维度、权重和课堂改进反馈方式。",
    action: "新增评价方案",
    categoryLabel: "评价类型",
    standardLabel: "评分维度与权重",
    cycleLabel: "评价频次",
    tip: "评价结果将作为课堂组织能力和教学质量指标的数据来源。"
  },
  EduTeacherGuidanceConfig: {
    key: "guidance",
    title: "学生反馈方案配置",
    description: "定义学习指导、答疑反馈、课堂关怀和成长支持评价权重。",
    action: "新增反馈方案",
    categoryLabel: "反馈类型",
    standardLabel: "反馈指标与权重",
    cycleLabel: "反馈频次",
    tip: "确认后的学生反馈将进入教师学生指导能力评价。"
  },
  EduTeacherResearchConfig: {
    key: "research",
    title: "教研成果认定",
    description: "配置教研活动、课题、公开课与成果的分级认定规则。",
    action: "新增认定规则",
    categoryLabel: "成果类型",
    standardLabel: "级别与计分标准",
    cycleLabel: "认定周期",
    tip: "审核通过的成果积分将进入教师教研创新能力评价。"
  },
  EduTeacherTrainingConfig: {
    key: "training",
    title: "培训学时规则",
    description: "配置年度培训要求、学时换算、达标条件与证明材料。",
    action: "新增学时规则",
    categoryLabel: "规则类型",
    standardLabel: "学时与换算标准",
    cycleLabel: "统计周期",
    tip: "培训记录按规则自动累计，并用于年度达标与成长画像。"
  }
};

const page = computed(
  () => pageMap[String(route.name)] || pageMap.EduTeacherLessonPlanConfig
);
const keyword = ref("");
const status = ref("");
const drawerVisible = ref(false);
const form = reactive<TeacherRule>({
  id: 0,
  name: "",
  category: "",
  scope: "全体专任教师",
  cycle: "",
  standard: "",
  evidence: "",
  scoreItems: [],
  pointStandards: [],
  roleRatios: [],
  trainingUnit: "学时",
  hoursPerUnit: 1,
  annualTarget: 48,
  annualCap: 0,
  status: "启用"
});

const records = computed(() => teacherRules[page.value.key]);
const filteredRecords = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return records.value.filter(item => {
    const matchesKeyword =
      !query ||
      [item.name, item.category, item.scope, item.standard].some(value =>
        value.toLowerCase().includes(query)
      );
    return matchesKeyword && (!status.value || item.status === status.value);
  });
});
const enabledCount = computed(
  () => records.value.filter(item => item.status === "启用").length
);
const evaluationWeight = computed(() =>
  (form.scoreItems || []).reduce((sum, item) => sum + Number(item.weight), 0)
);

watch(
  () => route.name,
  () => {
    keyword.value = "";
    status.value = "";
    drawerVisible.value = false;
  }
);

function resetForm() {
  Object.assign(form, {
    id: 0,
    name: "",
    category: "",
    scope: "全体专任教师",
    cycle: "",
    standard: "",
    evidence: "",
    scoreItems: [],
    pointStandards: [],
    roleRatios: [],
    trainingUnit: "学时",
    hoursPerUnit: 1,
    annualTarget: 48,
    annualCap: 0,
    status: "启用"
  });
}

function openForm(row?: any) {
  resetForm();
  if (row) {
    Object.assign(form, row, {
      scoreItems: (row.scoreItems || []).map(item => ({ ...item })),
      pointStandards: (row.pointStandards || []).map(item => ({ ...item })),
      roleRatios: (row.roleRatios || []).map(item => ({ ...item }))
    });
  }
  drawerVisible.value = true;
}

function addScoreItem() {
  form.scoreItems ||= [];
  form.scoreItems.push({
    key: `ITEM_${Date.now()}`,
    label: "新评分项",
    weight: 0
  });
}

function addPointStandard() {
  form.pointStandards ||= [];
  form.pointStandards.push({ level: "新级别", points: 0 });
}

function addRoleRatio() {
  form.roleRatios ||= [];
  form.roleRatios.push({ role: "新角色", ratio: 100 });
}

function recalculateLinkedRecords(ruleName: string) {
  const key = page.value.key;
  teacherBusinessRecords.value[key]
    .filter(item => item.templateName === ruleName)
    .forEach(item => {
      if (["evaluation", "guidance"].includes(key)) {
        const score = calculateEvaluationScore(item, form);
        item.metric = score === null ? "待评分" : `${score} 分`;
      }
      if (key === "research") {
        const points = calculateResearchPoints(item, form);
        item.researchPoints = points ?? 0;
        item.metric = points === null ? "待认定" : `${points} 分`;
      }
      if (key === "training") {
        const hours = calculateTrainingHours(item, form);
        item.trainingUnit = form.trainingUnit;
        item.trainingHours = hours ?? 0;
        item.metric = hours === null ? "待核算" : `${hours} 学时`;
      }
    });
}

function saveRule() {
  if (!form.name.trim() || !form.category.trim() || !form.standard.trim()) {
    message("请填写名称、类型和规则内容", { type: "warning" });
    return;
  }
  if (
    ["evaluation", "guidance"].includes(page.value.key) &&
    evaluationWeight.value !== 100
  ) {
    message(`评分项权重合计应为 100%，当前为 ${evaluationWeight.value}%`, {
      type: "warning"
    });
    return;
  }
  if (
    page.value.key === "research" &&
    (!(form.pointStandards || []).length || !(form.roleRatios || []).length)
  ) {
    message("请至少配置一个成果级别和一个参与角色", { type: "warning" });
    return;
  }
  if (
    page.value.key === "training" &&
    (!form.trainingUnit || Number(form.hoursPerUnit) <= 0)
  ) {
    message("请配置有效的计量单位和学时换算值", { type: "warning" });
    return;
  }
  if (form.id) {
    const index = records.value.findIndex(item => item.id === form.id);
    if (index >= 0) {
      const previousName = records.value[index].name;
      if (previousName !== form.name) {
        teacherBusinessRecords.value[page.value.key].forEach(item => {
          if (item.templateName === previousName) item.templateName = form.name;
        });
      }
      records.value.splice(index, 1, { ...form });
      recalculateLinkedRecords(form.name);
    }
  } else {
    records.value.unshift({ ...form, id: Date.now() });
  }
  drawerVisible.value = false;
  message(`${page.value.title}已保存`, { type: "success" });
}

function removeRule(row: any) {
  const relatedCount = teacherBusinessRecords.value[page.value.key].filter(
    item => item.templateName === row.name
  ).length;
  if (relatedCount) {
    message(`该规则已关联 ${relatedCount} 条业务记录，不能删除`, {
      type: "warning"
    });
    return;
  }
  ElMessageBox.confirm(`确认删除“${row.name}”？`, "提示", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  }).then(() => {
    const index = records.value.findIndex(item => item.id === row.id);
    if (index >= 0) records.value.splice(index, 1);
    message("配置项已删除", { type: "success" });
  });
}
</script>

<template>
  <div class="teacher-rules-page">
    <el-alert
      title="原型演示：本页包含尚未接入后端的区域，示例记录不代表真实业务数据。"
      type="warning"
      :closable="false"
      show-icon
      class="mb-4"
    />
    <section class="summary-grid">
      <article class="summary-card">
        <span>配置总数</span>
        <strong>{{ records.length }}<small> 项</small></strong>
        <p>配置记录</p>
      </article>
      <article class="summary-card">
        <span>启用中</span>
        <strong>{{ enabledCount }}<small> 项</small></strong>
        <p>可进入业务流程的规则</p>
      </article>
    </section>

    <section class="panel-card">
      <div class="panel-heading">
        <div>
          <h2>{{ page.title }}</h2>
        </div>
        <el-button data-action="primary" type="primary" :icon="Plus" @click="openForm()">
          {{ page.action }}
        </el-button>
      </div>
      <div class="query-bar">
        <el-input
          v-model="keyword"
          clearable
          placeholder="搜索配置"
          class="query-input"
        />
        <el-select v-model="status" clearable placeholder="状态">
          <el-option label="启用" value="启用" />
          <el-option label="停用" value="停用" />
        </el-select>
      </div>

      <el-table :data="filteredRecords" class="rules-table">
        <el-table-column prop="name" label="配置名称" min-width="190">
          <template #default="{ row }">
            <strong class="rule-name">{{ row.name }}</strong>
          </template>
        </el-table-column>
        <el-table-column
          prop="category"
          :label="page.categoryLabel"
          min-width="120"
        >
          <template #default="{ row }">
            <el-tag effect="plain">{{ row.category }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="scope" label="适用对象" min-width="150" />
        <el-table-column
          prop="cycle"
          :label="page.cycleLabel"
          min-width="150"
        />
        <el-table-column
          prop="standard"
          :label="page.standardLabel"
          min-width="280"
          show-overflow-tooltip
        />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag
              :type="row.status === '启用' ? 'success' : 'info'"
              effect="light"
            >
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" width="145">
          <template #default="{ row }">
            <el-button
              data-action="edit"
              link
              type="primary"
              :icon="EditPen"
              @click="openForm(row)"
            >
              编辑
            </el-button>
            <el-button data-action="danger" link type="danger" @click="removeRule(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <el-drawer
      v-model="drawerVisible"
      :title="form.id ? `编辑${page.title}` : page.action"
      size="500px"
    >
      <el-form label-width="104px">
        <el-form-item label="配置名称" required>
          <el-input v-model="form.name" placeholder="请输入配置名称" />
        </el-form-item>
        <el-form-item :label="page.categoryLabel" required>
          <el-input v-model="form.category" placeholder="请输入类型" />
        </el-form-item>
        <el-form-item label="适用对象">
          <el-select
            v-model="form.scope"
            filterable
            allow-create
            default-first-option
            class="w-full"
          >
            <el-option label="全体专任教师" value="全体专任教师" />
            <el-option label="专业课教师" value="专业课教师" />
            <el-option label="公共基础课教师" value="公共基础课教师" />
            <el-option label="教研组成员" value="教研组成员" />
          </el-select>
        </el-form-item>
        <el-form-item :label="page.cycleLabel">
          <el-input v-model="form.cycle" placeholder="请输入周期或频次" />
        </el-form-item>
        <el-form-item
          v-if="['evaluation', 'guidance'].includes(page.key)"
          label="评分指标"
          required
        >
          <div class="structured-editor">
            <div
              v-for="(item, index) in form.scoreItems"
              :key="item.key"
              class="structured-row score-row"
            >
              <el-input v-model="item.label" placeholder="指标名称" />
              <el-input-number
                v-model="item.weight"
                :min="0"
                :max="100"
                controls-position="right"
              />
              <span>%</span>
              <el-button
                data-action="danger"
                link
                type="danger"
                @click="form.scoreItems?.splice(index, 1)"
                >删除</el-button
              >
            </div>
            <div class="structured-actions">
              <el-button data-action="primary" link type="primary" @click="addScoreItem"
                >+ 添加评分项</el-button
              >
              <span :class="{ invalid: evaluationWeight !== 100 }"
                >权重合计 {{ evaluationWeight }}%</span
              >
            </div>
          </div>
        </el-form-item>
        <template v-if="page.key === 'research'">
          <el-form-item label="级别分值" required>
            <div class="structured-editor">
              <div
                v-for="(item, index) in form.pointStandards"
                :key="`${item.level}-${index}`"
                class="structured-row"
              >
                <el-input v-model="item.level" placeholder="成果级别" />
                <el-input-number
                  v-model="item.points"
                  :min="0"
                  controls-position="right"
                />
                <span>分</span>
                <el-button
                  data-action="danger"
                  link
                  type="danger"
                  @click="form.pointStandards?.splice(index, 1)"
                  >删除</el-button
                >
              </div>
              <el-button data-action="primary" link type="primary" @click="addPointStandard"
                >+ 添加成果级别</el-button
              >
            </div>
          </el-form-item>
          <el-form-item label="角色系数" required>
            <div class="structured-editor">
              <div
                v-for="(item, index) in form.roleRatios"
                :key="`${item.role}-${index}`"
                class="structured-row"
              >
                <el-input v-model="item.role" placeholder="参与角色" />
                <el-input-number
                  v-model="item.ratio"
                  :min="0"
                  :max="100"
                  controls-position="right"
                />
                <span>%</span>
                <el-button
                  data-action="danger"
                  link
                  type="danger"
                  @click="form.roleRatios?.splice(index, 1)"
                  >删除</el-button
                >
              </div>
              <el-button data-action="primary" link type="primary" @click="addRoleRatio"
                >+ 添加参与角色</el-button
              >
            </div>
          </el-form-item>
        </template>
        <template v-if="page.key === 'training'">
          <el-form-item label="计量单位" required>
            <el-select v-model="form.trainingUnit" class="w-full">
              <el-option label="学时" value="学时" />
              <el-option label="天" value="天" />
            </el-select>
          </el-form-item>
          <el-form-item label="单位换算" required>
            <div class="conversion-input">
              <span>每 1 {{ form.trainingUnit }}计</span>
              <el-input-number
                v-model="form.hoursPerUnit"
                :min="0.5"
                :step="0.5"
                controls-position="right"
              />
              <span>学时</span>
            </div>
          </el-form-item>
          <el-form-item label="年度目标">
            <el-input-number
              v-model="form.annualTarget"
              :min="0"
              controls-position="right"
            />
          </el-form-item>
          <el-form-item label="年度上限">
            <el-input-number
              v-model="form.annualCap"
              :min="0"
              controls-position="right"
            />
            <span class="field-tip">0 表示不限制</span>
          </el-form-item>
        </template>
        <el-form-item :label="page.standardLabel" required>
          <el-input
            v-model="form.standard"
            type="textarea"
            :rows="4"
            placeholder="请输入配置规则"
          />
        </el-form-item>
        <el-form-item label="证明材料">
          <el-input
            v-model="form.evidence"
            type="textarea"
            :rows="3"
            placeholder="请输入提交或留档材料"
          />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio value="启用">启用</el-radio>
            <el-radio value="停用">停用</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="drawerVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :icon="CircleCheck" @click="saveRule">
          保存
        </el-button>
      </template>
    </el-drawer>
  </div>
</template>

<style lang="scss" scoped>
.teacher-rules-page {
  box-sizing: border-box;
  min-width: 0;
  color: #1d3557;
}

.panel-heading h2 {
  margin: 0;
  font-size: 17px;
  color: #234766;
}

.panel-heading p,
.summary-card p {
  margin: 7px 0 0;
  font-size: 12px;
  color: #8496aa;
}

.summary-grid {
  display: grid;
  grid-template-columns: 1fr 1fr 2fr;
  gap: 16px;
  margin-bottom: 18px;
}

.summary-card,
.panel-card {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.summary-card {
  min-height: 116px;
  padding: 20px 22px;
}

.summary-card > span {
  font-size: 13px;
  color: #8092aa;
}

.summary-card strong {
  display: block;
  margin-top: 7px;
  font-size: 28px;
  color: #2468a8;
}

.summary-card strong small {
  font-size: 12px;
  font-weight: 400;
  color: #8293a8;
}

.tip-card {
  display: flex;
  gap: 14px;
  align-items: center;
}

.tip-card > .el-icon {
  display: grid;
  flex: none;
  width: 40px;
  height: 40px;
  color: #2468a8;
  background: #e9f3ff;
  border-radius: 11px;
}

.tip-card b {
  font-size: 14px;
  color: #345878;
}

.panel-card {
  padding: 23px 25px;
}

.panel-heading {
  display: flex;
  gap: 18px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

.query-bar {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  margin-bottom: 18px;
}

.query-input {
  width: 250px;
}

.query-bar .el-select {
  width: 110px;
}

.rules-table :deep(th.el-table__cell) {
  color: #7189a3;
  background: #f6f9fc;
}

.rule-name {
  font-size: 13px;
  color: #365a7a;
}

.structured-editor {
  width: 100%;
}

.structured-row {
  display: grid;
  grid-template-columns: minmax(120px, 1fr) 118px 22px 34px;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}

.structured-row > span,
.field-tip,
.structured-actions > span {
  font-size: 12px;
  color: #8293a8;
}

.structured-actions,
.conversion-input {
  display: flex;
  gap: 10px;
  align-items: center;
}

.structured-actions {
  justify-content: space-between;
}

.structured-actions .invalid {
  color: var(--el-color-danger);
}

.conversion-input > span {
  font-size: 13px;
  color: #667f98;
}

.field-tip {
  margin-left: 10px;
}

@media (width <= 900px) {
  .summary-grid {
    grid-template-columns: 1fr 1fr;
  }

  .tip-card {
    grid-column: 1 / -1;
  }

  .panel-heading {
    align-items: flex-start;
  }

  .query-bar {
    flex-wrap: wrap;
    justify-content: flex-end;
  }
}

@media (width <= 620px) {
  .panel-heading {
    flex-direction: column;
    align-items: flex-start;
  }

  .panel-heading > .el-button {
    width: 100%;
  }

  .summary-grid {
    grid-template-columns: 1fr;
  }

  .tip-card {
    grid-column: auto;
  }

  .panel-card {
    padding: 17px;
    overflow-x: auto;
  }

  .query-bar,
  .query-input,
  .query-bar .el-select {
    width: 100%;
  }

  .rules-table {
    min-width: 900px;
  }
}
</style>
