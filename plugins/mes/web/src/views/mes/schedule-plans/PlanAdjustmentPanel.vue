<script setup lang="ts">
import { computed, ref } from "vue";
import { getHttpErrorMessage } from "@/utils/http";
import { message, actionMessage } from "@/utils/message";
import {
  adjustSchedulePlan,
  type PlanAssignment,
  type PlanDetail,
} from "@plugins/mes/web/src/api/mesSchedulePlans";

const props = defineProps<{ plan: PlanDetail; editable: boolean }>();
const emit = defineEmits<{ open: [id: string] }>();
const operationId = ref("");
const start = ref<Date>();
const equipmentId = ref("");
const personId = ref("");
const note = ref("");
const dialogVisible = ref(false);
const busy = ref(false);
const error = ref("");
const operations = computed(() =>
  props.plan.operations.filter(op => props.plan.adjustment_options?.[op.operation_id]),
);
const options = computed(() => props.plan.adjustment_options?.[operationId.value]);
const time = (value: string) =>
  new Date(value).toLocaleString("zh-CN", { hour12: false });

function open() {
  operationId.value = operations.value[0]?.operation_id || "";
  resetFields();
  note.value = "";
  dialogVisible.value = true;
}

function resetFields() {
  start.value = undefined;
  equipmentId.value = "";
  personId.value = "";
  error.value = "";
}

async function save() {
  if (busy.value) return;
  if (!operationId.value || !note.value.trim() || !(start.value || equipmentId.value || personId.value)) {
    actionMessage("请选择工序，填写调整内容及原因", "warning");
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    const windowStart = new Date(props.plan.window_start_at);
    const plannedStart = start.value ? new Date(start.value) : undefined;
    plannedStart?.setSeconds(windowStart.getSeconds(), windowStart.getMilliseconds());
    const revised = await adjustSchedulePlan(props.plan.id, {
      version_no: props.plan.version_no,
      operation_id: operationId.value,
      planned_start_at: plannedStart?.toISOString(),
      equipment_id: equipmentId.value || undefined,
      production_person_id: personId.value || undefined,
      note: note.value.trim(),
    });
    dialogVisible.value = false;
    message("调整方案已生成，请核对方案后确认应用", { type: "success" });
    emit("open", revised.id);
  } catch (cause) {
    error.value = getHttpErrorMessage(cause, "排程调整失败");
  } finally {
    busy.value = false;
  }
}

function assignment(value: PlanAssignment) {
  return [
    `${time(value.start_at)} 至 ${time(value.end_at)}`,
    [value.equipment_name, value.production_person_name].filter(Boolean).join(" · "),
  ].filter(Boolean);
}
</script>

<template>
  <el-card v-if="plan.adjustment || (editable && operations.length)" shadow="never">
    <div class="heading">
      <h3>方案人工调整</h3>
      <el-button v-if="editable && operations.length" type="primary" @click="open">调整工序</el-button>
    </div>
    <template v-if="plan.adjustment">
      <el-descriptions :column="2" border>
        <el-descriptions-item label="调整人">
          {{ plan.adjustment.actor_name || plan.adjustment.actor_user_id || "—" }}
        </el-descriptions-item>
        <el-descriptions-item label="调整时间">{{ time(plan.adjustment.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="调整原因">{{ plan.adjustment.note }}</el-descriptions-item>
        <el-descriptions-item label="上一版本">
          <el-button link type="primary" @click="emit('open', plan.adjustment.previous_plan_id)">
            {{ plan.adjustment.previous_plan_no }}
          </el-button>
        </el-descriptions-item>
      </el-descriptions>
      <el-table :data="plan.adjustment.changes" border max-height="420" class="changes">
        <el-table-column prop="work_order_no" label="货品工单" min-width="120" />
        <el-table-column label="变更工序" min-width="135">
          <template #default="{ row }">
            {{ row.operation_name }} <el-tag v-if="row.is_requested" size="small">手动指定</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="调整前" min-width="205">
          <template #default="{ row }">
            <div v-for="line in assignment(row.before)" :key="line">{{ line }}</div>
          </template>
        </el-table-column>
        <el-table-column label="调整后" min-width="205">
          <template #default="{ row }">
            <div v-for="line in assignment(row.after)" :key="line">{{ line }}</div>
          </template>
        </el-table-column>
      </el-table>
    </template>
    <el-dialog
      v-model="dialogVisible" title="调整待确认方案" width="min(580px, 94vw)"
      :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy"
    >
      <p class="muted">填写要变更的项。系统按现有约束重新校验，关联工序可能随之调整。</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon class="changes" />
      <el-form label-width="100px" :disabled="busy" @submit.prevent="save">
        <el-form-item label="工序" required>
          <el-select v-model="operationId" filterable @change="resetFields">
            <el-option
              v-for="op in operations" :key="op.operation_id"
              :label="`${op.work_order_no} · ${op.operation_name}`" :value="op.operation_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="新开始时间">
          <el-date-picker v-model="start" type="datetime" format="YYYY-MM-DD HH:mm" time-format="HH:mm" :placeholder="options ? time(options.planned_start_at) : '选择时间'" />
        </el-form-item>
        <el-form-item v-if="options?.equipment.length" label="新设备">
          <el-select v-model="equipmentId" clearable filterable placeholder="选择设备">
            <el-option v-for="option in options.equipment" :key="option.id" :label="option.label" :value="option.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="options?.people.length" label="新人员">
          <el-select v-model="personId" clearable filterable placeholder="选择人员">
            <el-option v-for="option in options.people" :key="option.id" :label="option.label" :value="option.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="调整原因" required>
          <el-input v-model="note" type="textarea" maxlength="500" show-word-limit />
        </el-form-item>
        <div class="erp-form-actions">
          <el-button :disabled="busy" @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="busy">校验并保存调整</el-button>
        </div>
      </el-form>
    </el-dialog>
  </el-card>
</template>

<style scoped>
.heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.heading h3 {
  margin: 0;
}

.changes,
.el-form {
  margin-top: 20px;
}
</style>
