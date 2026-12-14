<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";
import {
  departmentOptions,
  inspectionTypeOptions
} from "@plugins/edu/web/src/views/education/inspection-materials/mock";
import {
  createInspectionTask,
  inspectionMaterialState,
  taskIndicatorCount
} from "@plugins/edu/web/src/views/education/inspection-materials/store";
import type {
  InspectionTask,
  InspectionTaskInput,
  InspectionType
} from "@plugins/edu/web/src/views/education/inspection-materials/types";

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "created", task: InspectionTask): void;
}>();

const dialogVisible = computed({
  get: () => props.modelValue,
  set: value => emit("update:modelValue", value)
});
const activeStep = ref(0);
const submitting = ref(false);
const formRef = ref<FormInstance>();

const createInitialForm = (): InspectionTaskInput => ({
  name: "2026年秋季开学工作检查",
  inspectionType: "opening",
  academicTerm: "2026-2027 第一学期",
  inspectionDate: "2026-10-15",
  issuer: "市教育局",
  owner: "周老师",
  departments: ["教务科", "学生科", "安全保卫科", "总务科"],
  templateId: "TPL-OPENING-2026",
  remark: "请各责任部门按指标完成材料复核并准备纸质装订。"
});

const form = reactive<InspectionTaskInput>(createInitialForm());
const rules: FormRules = {
  name: [{ required: true, message: "请输入任务名称", trigger: "blur" }],
  inspectionType: [
    { required: true, message: "请选择巡检类型", trigger: "change" }
  ],
  academicTerm: [
    { required: true, message: "请选择学年学期", trigger: "change" }
  ],
  inspectionDate: [
    { required: true, message: "请选择检查日期", trigger: "change" }
  ],
  issuer: [{ required: true, message: "请输入下发单位", trigger: "blur" }],
  owner: [{ required: true, message: "请输入负责人", trigger: "blur" }],
  departments: [
    { required: true, message: "请选择参与部门", trigger: "change" }
  ],
  templateId: [{ required: true, message: "请选择指标模板", trigger: "change" }]
};

const enabledTemplates = computed(() =>
  inspectionMaterialState.templates.filter(item => item.enabled)
);
const currentTemplate = computed(() =>
  enabledTemplates.value.find(item => item.id === form.templateId)
);
const inspectionTypeLabel = computed(
  () =>
    inspectionTypeOptions.find(item => item.value === form.inspectionType)
      ?.label || "-"
);

watch(
  () => props.modelValue,
  visible => {
    if (!visible) return;
    Object.assign(form, createInitialForm());
    activeStep.value = 0;
    // 模板来自后端，选择第一个可用模板作为默认值
    const first = enabledTemplates.value[0];
    form.templateId = first?.id || "";
    if (first?.inspectionType) form.inspectionType = first.inspectionType;
  }
);

function onTypeChange(value: InspectionType) {
  const matched = enabledTemplates.value.find(
    template => template.inspectionType === value
  );
  form.templateId = matched?.id || enabledTemplates.value[0]?.id || "";
  const label = inspectionTypeOptions.find(item => item.value === value)?.label;
  if (label) form.name = `2026年秋季${label}`;
}

async function nextStep() {
  if (activeStep.value === 0) {
    const valid = await formRef.value?.validate().catch(() => false);
    if (!valid) return;
  }
  if (activeStep.value < 2) activeStep.value += 1;
}

function previousStep() {
  if (activeStep.value > 0) activeStep.value -= 1;
}

async function submit() {
  submitting.value = true;
  try {
    const task = await createInspectionTask(form);
    ElMessage.success("巡检任务已创建，已生成待办资料目录");
    dialogVisible.value = false;
    emit("created", task);
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "任务创建失败，请稍后重试"
    );
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="dialogVisible"
    title="新建巡检任务"
    width="860px"
    destroy-on-close
    :close-on-click-modal="false"
    >
    <el-steps :active="activeStep" align-center finish-status="success">
      <el-step title="基本信息" description="设置检查时间与责任范围" />
      <el-step title="选择指标" description="确认一级和二级指标" />
      <el-step title="创建确认" description="生成待办资料目录" />
    </el-steps>

    <div class="step-body">
      <el-form
        v-if="activeStep === 0"
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="96px"
      >
        <el-form-item label="任务名称" prop="name">
          <el-input v-model="form.name" maxlength="50" show-word-limit />
        </el-form-item>
        <el-row :gutter="18">
          <el-col :span="12">
            <el-form-item label="巡检类型" prop="inspectionType">
              <el-select
                v-model="form.inspectionType"
                class="w-full"
                @change="onTypeChange"
              >
                <el-option
                  v-for="item in inspectionTypeOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="学年学期" prop="academicTerm">
              <el-select v-model="form.academicTerm" class="w-full">
                <el-option
                  label="2026-2027 第一学期"
                  value="2026-2027 第一学期"
                />
                <el-option
                  label="2025-2026 第二学期"
                  value="2025-2026 第二学期"
                />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="18">
          <el-col :span="12">
            <el-form-item label="检查日期" prop="inspectionDate">
              <el-date-picker
                v-model="form.inspectionDate"
                class="w-full"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="选择日期"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="下发单位" prop="issuer">
              <el-input v-model="form.issuer" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="18">
          <el-col :span="12">
            <el-form-item label="负责人" prop="owner">
              <el-input v-model="form.owner" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="指标模板" prop="templateId">
              <el-select v-model="form.templateId" class="w-full">
                <el-option
                  v-for="item in enabledTemplates"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="参与部门" prop="departments">
          <el-select
            v-model="form.departments"
            multiple
            collapse-tags
            collapse-tags-tooltip
            class="w-full"
          >
            <el-option
              v-for="item in departmentOptions"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>

      <div v-else-if="activeStep === 1" class="template-preview">
        <div class="template-summary">
          <div>
            <span>当前模板</span>
            <strong>{{ currentTemplate?.name }}</strong>
            <p>{{ currentTemplate?.description }}</p>
          </div>
          <div class="template-metrics">
            <b>{{ currentTemplate?.categories.length || 0 }}</b>
            <span>一级指标</span>
            <b>{{
              currentTemplate
                ? taskIndicatorCount({
                    categories: currentTemplate.categories
                  } as any)
                : 0
            }}</b>
            <span>二级指标</span>
          </div>
        </div>
        <el-scrollbar height="350px">
          <div
            v-for="category in currentTemplate?.categories"
            :key="category.id"
            class="category-row"
          >
            <span
              class="category-code"
              :style="{ backgroundColor: category.color }"
              >{{ category.code }}</span
            >
            <div>
              <strong>{{ category.name }}</strong>
              <p>{{ category.description }}</p>
              <div class="indicator-tags">
                <el-tag
                  v-for="indicator in category.indicators"
                  :key="indicator.id"
                  effect="plain"
                >
                  {{ indicator.code }} {{ indicator.name }}
                </el-tag>
              </div>
            </div>
          </div>
        </el-scrollbar>
      </div>

      <el-descriptions v-else :column="2" border>
        <el-descriptions-item label="任务名称" :span="2">
          {{ form.name }}
        </el-descriptions-item>
        <el-descriptions-item label="巡检类型">
          {{ inspectionTypeLabel }}
        </el-descriptions-item>
        <el-descriptions-item label="检查日期">
          {{ form.inspectionDate }}
        </el-descriptions-item>
        <el-descriptions-item label="下发单位">
          {{ form.issuer }}
        </el-descriptions-item>
        <el-descriptions-item label="负责人">
          {{ form.owner }}
        </el-descriptions-item>
        <el-descriptions-item label="指标模板" :span="2">
          {{ currentTemplate?.name }}（{{
            currentTemplate?.categories.length
          }}个一级指标）
        </el-descriptions-item>
        <el-descriptions-item label="参与部门" :span="2">
          {{ form.departments.join("、") }}
        </el-descriptions-item>
        <el-descriptions-item label="创建后状态" :span="2">
          <el-tag type="warning">待生成</el-tag>
          <span class="confirm-tip"
            >系统将按二级指标创建资料槽位，可继续上传现有材料或AI模拟生成。</span
          >
        </el-descriptions-item>
      </el-descriptions>
    </div>

    <template #footer>
      <el-button data-action="neutral" @click="dialogVisible = false">取消</el-button>
      <el-button data-action="neutral" v-if="activeStep > 0" @click="previousStep">上一步</el-button>
      <el-button data-action="neutral" v-if="activeStep < 2" type="primary" @click="nextStep">
        下一步
      </el-button>
      <el-button data-action="primary" v-else type="primary" :loading="submitting" @click="submit">
        创建并进入工作台
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.step-body {
  min-height: 390px;
  padding: 28px 14px 0;
}

.template-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 20px;
  margin-bottom: 14px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;

  span,
  p {
    color: var(--el-text-color-secondary);
  }

  strong {
    display: block;
    margin-top: 5px;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 6px 0 0;
    font-size: 13px;
  }
}

.template-metrics {
  display: grid;
  grid-template-columns: auto auto;
  gap: 2px 10px;
  align-items: baseline;
  min-width: 150px;

  b {
    font-size: 22px;
    color: var(--el-color-primary);
    text-align: right;
  }
}

.category-row {
  display: grid;
  grid-template-columns: 38px 1fr;
  gap: 12px;
  padding: 14px;
  margin-bottom: 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;

  p {
    margin: 4px 0 10px;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
}

.category-code {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  color: #fff;
  border-radius: 6px;
}

.indicator-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.confirm-tip {
  margin-left: 10px;
  color: var(--el-text-color-secondary);
}
</style>
