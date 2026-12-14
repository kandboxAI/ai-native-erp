<script lang="ts">
export type LabDetailsForm = {
  lab_no?: string | null;
  building_name?: string | null;
  manager_name?: string | null;
  planned_machine_count?: number | null;
  open_status_code?: "open" | "maintenance" | "closed" | null;
  remark?: string | null;
};
</script>

<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    columns?: 1 | 2;
    disabled?: boolean;
    numberLocked?: boolean;
    roomType?: string | null;
  }>(),
  {
    columns: 1,
    disabled: false,
    numberLocked: false,
    roomType: "training_room"
  }
);
const roomTypeLabel = computed(() =>
  props.roomType === "computer_lab" ? "机房" : "实训室"
);
const model = defineModel<LabDetailsForm>({
  default: () => ({ planned_machine_count: 0, open_status_code: "open" })
});

function update<K extends keyof LabDetailsForm>(
  field: K,
  value: LabDetailsForm[K]
) {
  model.value = { ...model.value, [field]: value };
}
</script>

<template>
  <section
    class="lab-details-fields"
    :class="{ 'two-columns': props.columns === 2 }"
    :aria-label="`${roomTypeLabel}信息`"
  >
    <div class="details-header span-all">
      <h3>{{ roomTypeLabel }}信息</h3>
    </div>
    <el-form-item :label="`${roomTypeLabel}编号`">
      <el-input
        :model-value="model.lab_no || ''"
        :disabled="props.disabled || props.numberLocked"
        maxlength="64"
        placeholder="留空自动生成，如 SX0001"
        @update:model-value="value => update('lab_no', String(value))"
      />
    </el-form-item>
    <el-form-item label="楼栋">
      <el-input
        :model-value="model.building_name || ''"
        :disabled="props.disabled"
        maxlength="128"
        @update:model-value="value => update('building_name', String(value))"
      />
    </el-form-item>
    <el-form-item label="负责人">
      <el-input
        :model-value="model.manager_name || ''"
        :disabled="props.disabled"
        maxlength="128"
        @update:model-value="value => update('manager_name', String(value))"
      />
    </el-form-item>
    <el-form-item label="规划机器数">
      <div class="capacity-field">
        <el-input-number
          :model-value="model.planned_machine_count ?? 0"
          :disabled="props.disabled"
          :min="0"
          :precision="0"
          class="full-width"
          @update:model-value="
            value => update('planned_machine_count', value ?? 0)
          "
        />
        <span>计算机机位上限，不含投影等配套设备</span>
      </div>
    </el-form-item>
    <el-form-item label="使用状态">
      <el-select
        :model-value="model.open_status_code || 'open'"
        :disabled="props.disabled"
        class="full-width"
        @update:model-value="value => update('open_status_code', value)"
      >
        <el-option label="开放使用" value="open" />
        <el-option label="维护中" value="maintenance" />
        <el-option label="暂停使用" value="closed" />
      </el-select>
    </el-form-item>
    <el-form-item label="备注" class="span-all">
      <el-input
        :model-value="model.remark || ''"
        :disabled="props.disabled"
        type="textarea"
        :rows="3"
        maxlength="2000"
        @update:model-value="value => update('remark', String(value))"
      />
    </el-form-item>
  </section>
</template>

<style scoped>
.lab-details-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  padding: 16px 16px 0;
  margin-top: 8px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.details-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-bottom: 12px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.details-header::before {
  flex: none;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--el-color-primary);
  border-radius: 2px;
}

.details-header h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-text-color-primary);
}

.lab-details-fields :deep(.el-form-item) {
  min-width: 0;
  margin-bottom: 16px;
}

.lab-details-fields :deep(.el-form-item__label) {
  font-weight: 400;
  color: var(--el-text-color-regular);
}

.two-columns {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 16px;
}

.span-all {
  grid-column: 1 / -1;
}

.full-width {
  width: 100%;
}

.capacity-field {
  display: grid;
  gap: 4px;
  width: 100%;
}

.capacity-field span {
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

@media (width <= 560px) {
  .two-columns {
    grid-template-columns: minmax(0, 1fr);
  }

  .lab-details-fields {
    padding: 14px 12px 0;
  }
}
</style>
