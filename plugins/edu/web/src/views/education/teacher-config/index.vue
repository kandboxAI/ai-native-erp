<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox } from "element-plus";
import {
  CircleCheck,
  EditPen,
  Plus,
  RefreshLeft,
  Ticket
} from "@element-plus/icons-vue";
import { message } from "@/utils/message";
import {
  abilityModelMeta,
  restoreAbilityDimensions,
  teacherAbilityDimensions,
  teacherBusinessRecords,
  teacherTaskTemplates,
  type AbilityDimension,
  type TaskTemplate
} from "./mock";
import {
  createDimensionRow,
  dimensionRowsFromServer,
  hydratePortrait,
  removeDimensionRow,
  updateDimensionRow
} from "../teacher-portrait/store";

defineOptions({ name: "EduTeacherConfig" });

const route = useRoute();
const isAbility = computed(() => route.name === "EduTeacherAbilityModel");
/** 能力维度：后端画像维度（`edu_eval_portrait_dimension`）优先，否则演示维度。 */
const abilityDimensions = ref<AbilityDimension[]>([
  ...teacherAbilityDimensions.value
]);
const usingServerDimensions = ref(false);
const taskTemplates = teacherTaskTemplates;

/** 拉后端画像维度与指标，成功后切换到服务端口径。 */
async function hydrateAbilityDimensions() {
  const ready = await hydratePortrait().catch(() => false);
  if (!ready) return;
  usingServerDimensions.value = true;
  abilityDimensions.value = dimensionRowsFromServer() as AbilityDimension[];
}

onMounted(hydrateAbilityDimensions);

const abilityDrawerVisible = ref(false);
const taskDrawerVisible = ref(false);
const abilityForm = reactive<AbilityDimension>({
  id: 0,
  name: "",
  code: "",
  weight: 10,
  target: 90,
  benchmark: 100,
  source: "",
  description: "",
  color: "#2468a8",
  status: "启用"
});
const taskForm = reactive<TaskTemplate>({
  id: 0,
  name: "",
  category: "能力提升",
  target: "全体专任教师",
  period: "30 天",
  evidence: "",
  status: "启用"
});
const taskQuery = reactive({ keyword: "", category: "", status: "" });

const activeDimensions = computed(() =>
  abilityDimensions.value.filter(item => item.status === "启用")
);
const totalWeight = computed(() =>
  activeDimensions.value.reduce(
    (sum, item) => sum + Number(item.weight || 0),
    0
  )
);
const filteredTaskTemplates = computed(() =>
  taskTemplates.value.filter(item => {
    const keyword = taskQuery.keyword.trim();
    return (
      (!keyword ||
        [item.name, item.target, item.evidence].some(value =>
          value.toLowerCase().includes(keyword.toLowerCase())
        )) &&
      (!taskQuery.category || item.category === taskQuery.category) &&
      (!taskQuery.status || item.status === taskQuery.status)
    );
  })
);

function resetAbilityForm() {
  Object.assign(abilityForm, {
    id: 0,
    name: "",
    code: "",
    weight: 10,
    target: 90,
    benchmark: 100,
    source: "",
    description: "",
    color: "#2468a8",
    status: "启用"
  });
}

function resetTaskForm() {
  Object.assign(taskForm, {
    id: 0,
    name: "",
    category: "能力提升",
    target: "全体专任教师",
    period: "30 天",
    evidence: "",
    status: "启用"
  });
}

function openAbilityForm(row?: any) {
  resetAbilityForm();
  if (row) Object.assign(abilityForm, row, { target: row.target ?? 90 });
  abilityDrawerVisible.value = true;
}

function openTaskForm(row?: any) {
  resetTaskForm();
  if (row) Object.assign(taskForm, row);
  taskDrawerVisible.value = true;
}

async function saveAbility() {
  if (!abilityForm.name.trim() || !abilityForm.code.trim()) {
    message("请填写维度名称和编码", { type: "warning" });
    return;
  }
  if (usingServerDimensions.value) {
    try {
      if (abilityForm.id) {
        await updateDimensionRow(String(abilityForm.id), abilityForm as any);
      } else {
        await createDimensionRow(abilityForm as any);
      }
      await hydrateAbilityDimensions();
    } catch (error) {
      message((error as any)?.response?.data?.message || "画像维度保存失败", {
        type: "error"
      });
      return;
    }
  } else if (abilityForm.id) {
    const index = abilityDimensions.value.findIndex(
      item => item.id === abilityForm.id
    );
    abilityDimensions.value.splice(index, 1, { ...abilityForm });
  } else {
    abilityDimensions.value.push({ ...abilityForm, id: Date.now() });
  }
  abilityDrawerVisible.value = false;
  message("能力维度已保存", { type: "success" });
}

function saveAbilityModel() {
  if (totalWeight.value !== 100) {
    message(`启用维度的权重合计应为 100%，当前为 ${totalWeight.value}%`, {
      type: "warning"
    });
    return;
  }
  message("能力模型配置已保存", { type: "success" });
}

function restoreAbilityModel() {
  if (usingServerDimensions.value) {
    void hydrateAbilityDimensions();
    message("已重新同步服务端能力模型", { type: "success" });
    return;
  }
  restoreAbilityDimensions();
  message("已恢复默认能力模型", { type: "success" });
}

function removeAbility(row: any) {
  ElMessageBox.confirm(`确认移除“${row.name}”维度？`, "提示", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  }).then(async () => {
    if (usingServerDimensions.value) {
      try {
        await removeDimensionRow(String(row.id));
        await hydrateAbilityDimensions();
      } catch (error) {
        const detail = (error as any)?.response?.data?.message;
        message(detail || "该维度下仍有指标，请先删除指标", { type: "error" });
        return;
      }
    } else {
      abilityDimensions.value = abilityDimensions.value.filter(
        item => item.id !== row.id
      );
    }
    message("已移除能力维度", { type: "success" });
  });
}

function saveTaskTemplate() {
  if (!taskForm.name.trim()) {
    message("请填写任务模板名称", { type: "warning" });
    return;
  }
  if (taskForm.id) {
    const index = taskTemplates.value.findIndex(
      item => item.id === taskForm.id
    );
    const previousName = taskTemplates.value[index]?.name;
    if (previousName && previousName !== taskForm.name) {
      teacherBusinessRecords.value.growth.forEach(item => {
        if (item.templateName === previousName) {
          item.templateName = taskForm.name;
        }
      });
    }
    taskTemplates.value.splice(index, 1, { ...taskForm });
  } else {
    taskTemplates.value.unshift({ ...taskForm, id: Date.now() });
  }
  taskDrawerVisible.value = false;
  message("成长任务模板已保存", { type: "success" });
}

function removeTaskTemplate(row: any) {
  const relatedCount = teacherBusinessRecords.value.growth.filter(
    item => item.templateName === row.name
  ).length;
  if (relatedCount) {
    message(`该模板已关联 ${relatedCount} 条成长任务，不能删除`, {
      type: "warning"
    });
    return;
  }
  ElMessageBox.confirm(`确认删除“${row.name}”模板？`, "提示", {
    confirmButtonClass: "app-button-danger",
    type: "warning"
  }).then(() => {
    taskTemplates.value = taskTemplates.value.filter(
      item => item.id !== row.id
    );
    message("已删除成长任务模板", { type: "success" });
  });
}
</script>

<template>
  <div class="teacher-config-page">
    <el-alert
      title="原型演示：本页包含尚未接入后端的区域，示例记录不代表真实业务数据。"
      type="warning"
      :closable="false"
      show-icon
      class="mb-4"
    />
    <section v-if="isAbility" class="config-section">
      <div class="ability-summary">
        <div class="summary-card">
          <span>启用维度</span
          ><strong>{{ activeDimensions.length }}<small> 个</small></strong>
          <p>当前能力评价覆盖项</p>
        </div>
        <div class="summary-card">
          <span>权重合计</span
          ><strong :class="{ warning: totalWeight !== 100 }"
            >{{ totalWeight }}<small>%</small></strong
          >
          <p>
            {{ totalWeight === 100 ? "模型权重配置完整" : "请调整为 100%" }}
          </p>
        </div>
      </div>

      <div class="model-meta panel-card">
        <div>
          <span>模型版本</span>
          <el-input v-model="abilityModelMeta.version" />
        </div>
        <div>
          <span>适用范围</span>
          <el-select v-model="abilityModelMeta.scope">
            <el-option label="全体专任教师" value="全体专任教师" />
            <el-option label="专业课教师" value="专业课教师" />
            <el-option label="公共基础课教师" value="公共基础课教师" />
          </el-select>
        </div>
        <div>
          <span>评价周期</span>
          <el-select v-model="abilityModelMeta.period">
            <el-option label="按学期评价" value="按学期评价" />
            <el-option label="按学年评价" value="按学年评价" />
            <el-option label="按月滚动评价" value="按月滚动评价" />
          </el-select>
        </div>
        <p>画像总分将使用当前启用版本及其适用范围计算。</p>
      </div>

      <article class="panel-card">
        <div class="panel-heading">
          <div>
            <h2>能力模型配置</h2>
            <p>定义评价维度、权重与数据来源；建议保留 4—6 个核心维度。</p>
          </div>
          <div class="header-actions">
            <el-button data-action="warning" :icon="RefreshLeft" @click="restoreAbilityModel"
              >恢复默认</el-button
            ><el-button data-action="primary" :icon="CircleCheck" @click="saveAbilityModel"
              >保存配置</el-button
            ><el-button data-action="primary" type="primary" :icon="Plus" @click="openAbilityForm()"
              >新增维度</el-button
            >
          </div>
        </div>
        <el-table :data="abilityDimensions" class="config-table">
          <el-table-column prop="name" label="能力维度" min-width="145"
            ><template #default="{ row }"
              ><span class="dimension-name"
                ><i :style="{ background: row.color }" />{{ row.name }}</span
              ><small>{{ row.code }}</small></template
            ></el-table-column
          >
          <el-table-column
            prop="description"
            label="评价说明"
            min-width="260"
            show-overflow-tooltip
          />
          <el-table-column
            prop="source"
            label="数据来源"
            min-width="190"
            show-overflow-tooltip
          />
          <el-table-column prop="weight" label="权重" width="120"
            ><template #default="{ row }"
              ><el-progress
                :percentage="row.weight"
                :stroke-width="7"
                :show-text="false"
                :color="row.color"
              /><b class="weight-text">{{ row.weight }}%</b></template
            ></el-table-column
          >
          <el-table-column prop="target" label="岗位目标" width="100"
            ><template #default="{ row }"
              ><strong class="target-text"
                >{{ row.target ?? 90 }} 分</strong
              ></template
            ></el-table-column
          ><el-table-column prop="benchmark" label="数据基准" width="100"
            ><template #default="{ row }"
              ><strong class="target-text"
                >{{ row.benchmark ?? 100 }} 分</strong
              ></template
            ></el-table-column
          >
          <el-table-column prop="status" label="状态" width="90"
            ><template #default="{ row }"
              ><el-tag
                :type="row.status === '启用' ? 'success' : 'info'"
                effect="light"
                >{{ row.status }}</el-tag
              ></template
            ></el-table-column
          >
          <el-table-column label="操作" fixed="right" width="145"
            ><template #default="{ row }"
              ><el-button
                data-action="edit"
                link
                type="primary"
                :icon="EditPen"
                @click="openAbilityForm(row)"
                >编辑</el-button
              ><el-button data-action="warning" link type="danger" @click="removeAbility(row)"
                >移除</el-button
              ></template
            ></el-table-column
          >
        </el-table>
      </article>
    </section>

    <section v-else class="config-section">
      <div class="task-intro">
        <div class="intro-icon"><Ticket /></div>
        <div>
          <strong>从模板到发展计划</strong>
          <p>
            任务模板定义目标对象、默认周期与完成凭证；后续接入后端后，可由教研管理员批量下达并跟踪完成情况。
          </p>
        </div>
        <el-tag type="success" effect="light"
          >{{
            taskTemplates.filter(item => item.status === "启用").length
          }}
          个模板启用中</el-tag
        >
      </div>
      <article class="panel-card">
        <div class="panel-heading">
          <div>
            <h2>成长任务模板</h2>
            <p>沉淀可复用模板，供业务管理按教师、部门或岗位下达。</p>
          </div>
          <el-button data-action="primary" type="primary" :icon="Plus" @click="openTaskForm()"
            >新增任务模板</el-button
          >
        </div>
        <div class="query-bar">
          <el-input
            v-model="taskQuery.keyword"
            placeholder="搜索模板名称、对象或凭证"
            clearable
            class="query-keyword"
          /><el-select
            v-model="taskQuery.category"
            clearable
            placeholder="任务类型"
            ><el-option label="能力提升" value="能力提升" /><el-option
              label="教研实践"
              value="教研实践" /><el-option
              label="培训进修"
              value="培训进修" /></el-select
          ><el-select v-model="taskQuery.status" clearable placeholder="状态"
            ><el-option label="启用" value="启用" /><el-option
              label="停用"
              value="停用"
          /></el-select>
        </div>
        <el-table :data="filteredTaskTemplates" class="config-table"
          ><el-table-column prop="name" label="任务模板" min-width="220"
            ><template #default="{ row }"
              ><strong class="task-name">{{ row.name }}</strong></template
            ></el-table-column
          ><el-table-column prop="category" label="任务类型" min-width="120"
            ><template #default="{ row }"
              ><el-tag effect="plain">{{ row.category }}</el-tag></template
            ></el-table-column
          ><el-table-column
            prop="target"
            label="适用对象"
            min-width="150"
          /><el-table-column
            prop="period"
            label="默认周期"
            width="110"
          /><el-table-column
            prop="evidence"
            label="完成凭证"
            min-width="210"
            show-overflow-tooltip
          /><el-table-column prop="status" label="状态" width="90"
            ><template #default="{ row }"
              ><el-tag
                :type="row.status === '启用' ? 'success' : 'info'"
                effect="light"
                >{{ row.status }}</el-tag
              ></template
            ></el-table-column
          ><el-table-column label="操作" fixed="right" width="145"
            ><template #default="{ row }"
              ><el-button
                data-action="edit"
                link
                type="primary"
                :icon="EditPen"
                @click="openTaskForm(row)"
                >编辑</el-button
              ><el-button data-action="danger" link type="danger" @click="removeTaskTemplate(row)"
                >删除</el-button
              ></template
            ></el-table-column
          ></el-table
        >
      </article>
    </section>

    <el-drawer
      v-model="abilityDrawerVisible"
      :title="abilityForm.id ? '编辑能力维度' : '新增能力维度'"
      size="470px"
      ><el-form label-width="92px"
        ><el-form-item label="维度名称" required
          ><el-input
            v-model="abilityForm.name"
            placeholder="例如：课程设计" /></el-form-item
        ><el-form-item label="维度编码" required
          ><el-input
            v-model="abilityForm.code"
            placeholder="例如：COURSE_DESIGN" /></el-form-item
        ><el-form-item label="权重"
          ><el-input-number
            v-model="abilityForm.weight"
            :min="0"
            :max="100"
            class="w-full"
          /><span class="form-tip"
            >启用维度的权重总和需要为 100%</span
          ></el-form-item
        ><el-form-item label="岗位目标"
          ><el-input-number
            v-model="abilityForm.target"
            :min="0"
            :max="100"
            class="w-full"
          /><span class="form-tip"
            >用于教师画像中当前能力与岗位要求的对比</span
          ></el-form-item
        ><el-form-item label="数据基准"
          ><el-input-number
            v-model="abilityForm.benchmark"
            :min="1"
            class="w-full"
          /><span class="form-tip"
            >原始业务数据达到该值时折算为 100 分，例如教研积分或培训学时</span
          ></el-form-item
        ><el-form-item label="数据来源"
          ><el-select
            v-model="abilityForm.source"
            filterable
            allow-create
            default-first-option
            placeholder="选择或录入数据来源"
            class="w-full"
            ><el-option label="备课检查" value="备课检查" /><el-option
              label="听评课结果"
              value="听评课结果" /><el-option
              label="学生反馈"
              value="学生反馈" /><el-option
              label="教研成果积分"
              value="教研成果积分" /><el-option
              label="培训学时记录"
              value="培训学时记录" /></el-select></el-form-item
        ><el-form-item label="评价说明"
          ><el-input
            v-model="abilityForm.description"
            type="textarea"
            :rows="3" /></el-form-item
        ><el-form-item label="展示颜色"
          ><el-color-picker v-model="abilityForm.color" /></el-form-item
        ><el-form-item label="状态"
          ><el-radio-group v-model="abilityForm.status"
            ><el-radio value="启用">启用</el-radio
            ><el-radio value="停用">停用</el-radio></el-radio-group
          ></el-form-item
        ></el-form
      ><template #footer
        ><el-button data-action="neutral" @click="abilityDrawerVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="saveAbility"
          >保存</el-button
        ></template
      ></el-drawer
    >

    <el-drawer
      v-model="taskDrawerVisible"
      :title="taskForm.id ? '编辑任务模板' : '新增任务模板'"
      size="470px"
      ><el-form label-width="92px"
        ><el-form-item label="模板名称" required
          ><el-input
            v-model="taskForm.name"
            placeholder="例如：项目化教学案例沉淀" /></el-form-item
        ><el-form-item label="任务类型"
          ><el-select v-model="taskForm.category" class="w-full"
            ><el-option label="能力提升" value="能力提升" /><el-option
              label="教研实践"
              value="教研实践" /><el-option
              label="培训进修"
              value="培训进修" /></el-select></el-form-item
        ><el-form-item label="适用对象"
          ><el-input
            v-model="taskForm.target"
            placeholder="例如：全体专任教师" /></el-form-item
        ><el-form-item label="默认周期"
          ><el-input
            v-model="taskForm.period"
            placeholder="例如：30 天或本学期" /></el-form-item
        ><el-form-item label="完成凭证"
          ><el-input
            v-model="taskForm.evidence"
            type="textarea"
            :rows="3"
            placeholder="说明需要提交的材料" /></el-form-item
        ><el-form-item label="状态"
          ><el-radio-group v-model="taskForm.status"
            ><el-radio value="启用">启用</el-radio
            ><el-radio value="停用">停用</el-radio></el-radio-group
          ></el-form-item
        ></el-form
      ><template #footer
        ><el-button data-action="neutral" @click="taskDrawerVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" @click="saveTaskTemplate"
          >保存</el-button
        ></template
      ></el-drawer
    >
  </div>
</template>

<style lang="scss" scoped>
.teacher-config-page {
  box-sizing: border-box;
  min-width: 0;
  color: #1d3557;
}

.config-section {
  width: 100%;
  margin: 0 auto;
}

.header-actions {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 10px;
}

.model-meta {
  display: grid;
  grid-template-columns: repeat(3, minmax(180px, 1fr)) 1.4fr;
  gap: 16px;
  align-items: end;
  padding: 18px 22px;
  margin-bottom: 18px;
}

.model-meta > div > span {
  display: block;
  margin-bottom: 7px;
  font-size: 12px;
  color: #7288a1;
}

.model-meta .el-select {
  width: 100%;
}

.model-meta p {
  margin: 0 0 8px;
  font-size: 12px;
  line-height: 1.7;
  color: #8a9bad;
}

.ability-summary {
  display: grid;
  grid-template-columns: 1fr 1fr 1.8fr;
  gap: 16px;
  margin-bottom: 18px;
}

.summary-card,
.panel-card,
.task-intro {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.summary-card {
  min-height: 118px;
  padding: 20px 22px;
}

.summary-card > span {
  font-size: 13px;
  color: #8092aa;
}

.summary-card strong {
  display: block;
  margin-top: 6px;
  font-size: 28px;
  color: #2468a8;
}

.summary-card strong small {
  margin-left: 3px;
  font-size: 12px;
  font-weight: 400;
  color: #8293a8;
}

.summary-card strong.warning {
  color: #d58b27;
}

.summary-card p {
  margin: 6px 0 0;
  font-size: 12px;
  color: #95a4b5;
}

.tip-card {
  display: flex;
  gap: 13px;
  align-items: center;
}

.tip-card > .el-icon {
  display: grid;
  flex: none;
  width: 37px;
  height: 37px;
  color: #2468a8;
  background: #e9f3ff;
  border-radius: 10px;
}

.tip-card svg {
  width: 19px;
  height: 19px;
}

.tip-card strong {
  margin: 0;
  font-size: 15px;
  color: #345878;
}

.tip-card p {
  max-width: 380px;
  line-height: 1.65;
}

.panel-card {
  padding: 23px 25px;
}

.panel-heading {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}

.panel-heading h2 {
  margin: 0;
  font-size: 17px;
  color: #294969;
}

.panel-heading p {
  margin: 6px 0 0;
  font-size: 12px;
  color: #899aaf;
}

.config-table :deep(th.el-table__cell) {
  color: #7189a3;
  background: #f6f9fc;
}

.dimension-name {
  display: flex;
  gap: 7px;
  align-items: center;
  font-weight: 600;
  color: #385978;
}

.dimension-name i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.dimension-name + small {
  display: block;
  margin: 4px 0 0 15px;
  font-size: 10px;
  color: #9aa8b8;
}

.weight-text {
  display: block;
  margin-top: 5px;
  font-size: 12px;
  color: #587390;
}

.target-text {
  font-size: 13px;
  color: #2b6da9;
}

.task-intro {
  display: flex;
  gap: 15px;
  align-items: center;
  padding: 19px 23px;
  margin-bottom: 18px;
}

.intro-icon {
  display: grid;
  flex: none;
  width: 43px;
  height: 43px;
  color: #7a61cf;
  background: #f0ecff;
  border-radius: 12px;
}

.intro-icon svg {
  width: 21px;
  height: 21px;
  margin: auto;
}

.task-intro strong {
  font-size: 15px;
  color: #355875;
}

.task-intro p {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: #8497ac;
}

.task-intro .el-tag {
  margin-left: auto;
}

.query-bar {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  margin-bottom: 18px;
}

.query-bar .el-select {
  width: 140px;
}

.query-keyword {
  width: 290px;
}

.task-name {
  font-size: 13px;
  color: #3b5b79;
}

.form-tip {
  display: block;
  margin-top: 5px;
  font-size: 11px;
  color: #99a7b7;
}

@media (width <= 900px) {
  .ability-summary {
    grid-template-columns: 1fr 1fr;
  }

  .model-meta {
    grid-template-columns: 1fr 1fr;
  }

  .tip-card {
    grid-column: 1 / -1;
  }

  .task-intro {
    align-items: flex-start;
  }

  .task-intro .el-tag {
    margin-left: 0;
  }

  .query-bar {
    flex-wrap: wrap;
  }

  .query-keyword {
    width: min(100%, 290px);
  }
}

@media (width <= 620px) {
  .model-meta {
    grid-template-columns: 1fr;
  }

  .header-actions {
    width: 100%;
  }

  .header-actions .el-button {
    flex: 1;
  }

  .ability-summary {
    grid-template-columns: 1fr;
  }

  .tip-card {
    grid-column: auto;
  }

  .panel-card {
    padding: 17px;
  }

  .panel-heading {
    flex-direction: column;
    align-items: flex-start;
  }

  .task-intro {
    flex-wrap: wrap;
  }

  .query-bar,
  .query-bar .el-select,
  .query-keyword {
    width: 100%;
  }

  .config-table {
    min-width: 720px;
  }
}
</style>
