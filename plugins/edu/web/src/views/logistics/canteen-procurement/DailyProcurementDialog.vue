<template>
  <el-dialog
    :model-value="modelValue"
    title="按当天人数生成日采购计划"
    width="min(800px, 94vw)"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-alert
      title="沿用所选日期的菜品、选择比例和配方，按各餐人数重新计算食材需求，并扣除当前库存与在途量。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-form label-width="100px" class="daily-form" @submit.prevent="submit">
      <el-form-item label="采购日期">
        <el-select v-model="purchaseDate" :disabled="saving" @change="loadDate">
          <el-option
            v-for="day in source?.menu_snapshot ?? []"
            :key="day.date"
            :label="day.date"
            :value="day.date"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="当天预算">
        <el-input-number
          v-model="budgetAmount"
          :min="0.01"
          :precision="2"
          :disabled="loading || saving"
        />
        <span class="unit">元</span>
      </el-form-item>
    </el-form>
    <el-alert
      v-if="existing"
      :title="`当天已有${statusLabel(existing.status_code)}，${existing.status_code === 'draft' ? '重新生成会覆盖原草稿的买量和价格调整。' : '请查看原计划，撤回确认后才能重新生成。'}`"
      type="warning"
      :closable="false"
      show-icon
    />
    <el-table v-loading="loading" :data="headcounts" class="daily-headcount">
      <el-table-column label="餐次" width="85"
        ><template #default="{ row }">{{
          mealLabels[row.meal_type]
        }}</template></el-table-column
      >
      <el-table-column
        v-for="field in countFields"
        :key="field.key"
        :label="field.label"
        min-width="175"
      >
        <template #default="{ row }"
          ><el-input-number
            v-model="row[field.key]"
            :min="0"
            :precision="0"
            :disabled="saving || existingLocked"
            controls-position="right"
        /></template>
      </el-table-column>
    </el-table>
    <p>不供餐的餐次填写零；系统同时校验当天预算及有效日采购合计是否超过周期总预算。每日库存以生成时的实际可用量为准。</p>
    <footer class="erp-form-actions">
      <div class="erp-form-actions__primary">
        <el-button :disabled="saving" @click="emit('update:modelValue', false)"
          >取消</el-button
        >
        <el-button
          type="primary"
          :loading="saving"
          :disabled="loading || existingLocked || !headcounts.length"
          @click="submit"
          >{{ existing ? "按新人数重新生成" : "生成日采购草稿" }}</el-button
        >
      </div>
    </footer>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  generateDailyProcurement,
  getPlan,
  toNumber,
  type DailyMealHeadcount,
  type PlanDetail,
} from "@plugins/edu/web/src/api/eduCanteenProcurement";

const props = defineProps<{
  modelValue: boolean;
  source?: PlanDetail;
  initialDate?: string;
}>();
const emit = defineEmits<{
  "update:modelValue": [value: boolean];
  generated: [plan: PlanDetail];
}>();
const purchaseDate = ref("");
const budgetAmount = ref(0);
const headcounts = ref<DailyMealHeadcount[]>([]);
const loading = ref(false);
const saving = ref(false);
const mealLabels = { breakfast: "早餐", lunch: "午餐", dinner: "晚餐" };
const countFields = [
  { key: "student_male_count", label: "男生人数" },
  { key: "student_female_count", label: "女生人数" },
  { key: "staff_count", label: "教职工人数" },
];
const existing = computed(() =>
  props.source?.daily_plans?.find(
    (row) =>
      row.start_date === purchaseDate.value && row.status_code !== "cancelled",
  ),
);
const existingLocked = computed(() =>
  Boolean(
    existing.value &&
    (existing.value.status_code !== "draft" ||
      !hasPerms("canteen_plan:update")),
  ),
);
const statusLabel = (value: string) =>
  ({
    draft: "日采购草稿",
    confirmed: "已确认的日采购",
    purchasing: "采购中的日采购",
    completed: "已完成的日采购",
  })[value] ?? value;
let requestVersion = 0;

async function loadDate() {
  const version = ++requestVersion;
  loading.value = true;
  headcounts.value = [];
  const source = props.source;
  const day = source?.menu_snapshot.find(
    (row) => row.date === purchaseDate.value,
  );
  if (!source || !day) {
    loading.value = false;
    return;
  }
  const forecast = source.generation_config?.daily_procurement_forecast?.find(
    (row) => row.date === purchaseDate.value,
  );
  budgetAmount.value = Math.max(
    0.01,
    Math.round(
      (forecast ? toNumber(forecast.estimated_amount) : toNumber(source.budget_amount) /
        Math.max(source.menu_snapshot.length, 1)) *
        100,
    ) / 100,
  );
  try {
    const previous = existing.value
      ? (await getPlan(existing.value.id)).data
      : undefined;
    if (version !== requestVersion) return;
    if (previous) budgetAmount.value = toNumber(previous.budget_amount);
    const overrides =
      previous?.generation_config?.headcounts ??
      previous?.menu_snapshot.flatMap((row) => row.meals) ??
      [];
    headcounts.value = day.meals.map((meal) => {
      const counts =
        overrides.find((row) => row.meal_type === meal.meal_type) ?? meal;
      return {
        date: purchaseDate.value,
        meal_type: meal.meal_type,
        student_male_count: counts.student_male_count ?? 0,
        student_female_count: counts.student_female_count ?? 0,
        staff_count: counts.staff_count ?? 0,
      };
    });
  } catch (error) {
    if (version === requestVersion)
      ElMessage.error(getHttpErrorMessage(error, "当天就餐人数加载失败"));
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}

watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) {
      ++requestVersion;
      return;
    }
    const dates = props.source?.menu_snapshot.map((day) => day.date) ?? [];
    purchaseDate.value = dates.includes(props.initialDate)
      ? props.initialDate!
      : dates.includes(dayjs().format("YYYY-MM-DD"))
        ? dayjs().format("YYYY-MM-DD")
        : (dates[0] ?? "");
    void loadDate();
  },
);

async function submit() {
  if (!props.source || loading.value || saving.value || existingLocked.value)
    return;
  const counts = headcounts.value;
  if (
    !counts.length ||
    !counts.every((row) =>
      [row.student_male_count, row.student_female_count, row.staff_count].every(
        (value) => Number.isSafeInteger(value) && value >= 0,
      ),
    ) ||
    !counts.some(
      (row) =>
        row.student_male_count + row.student_female_count + row.staff_count > 0,
    )
  ) {
    ElMessage.warning("请填写当天各餐人数，至少一个餐次的就餐人数大于零");
    return;
  }
  if (!Number.isFinite(budgetAmount.value) || budgetAmount.value <= 0) {
    ElMessage.warning("请填写当天预算");
    return;
  }
  saving.value = true;
  try {
    if (existing.value)
      await ElMessageBox.confirm(
        "重新生成将覆盖当天草稿的计划买量、实际买量和价格调整，是否继续？",
        "重新生成日采购",
        { type: "warning" },
      );
    const response = await generateDailyProcurement(props.source.id, {
      purchase_date: purchaseDate.value,
      budget_amount: budgetAmount.value,
      headcounts: counts.map((row) => ({ ...row })),
      replace_draft: Boolean(existing.value),
    });
    emit("update:modelValue", false);
    emit("generated", response.data);
    ElMessage.success("日采购草稿已生成，请核对后确认采购");
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error, "日采购计划生成失败"));
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.daily-form {
  margin-top: 20px;
}
.daily-headcount {
  margin-top: 20px;
}
.unit {
  margin-left: 8px;
}
</style>
