<script setup lang="ts">
import { ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { getWarehouseReviewConfig, saveWarehouseReviewConfig, type WarehouseReviewConfig } from "@plugins/inv/web/src/api/inventoryManagement";

const props = defineProps<{ modelValue: boolean; warehouseId: string }>();
const emit = defineEmits<{ (e: "update:modelValue", value: boolean): void }>();
const config = ref<WarehouseReviewConfig | null>(null);
const selected = ref<Record<string, string>>({});
const enabled = ref(false);
const loading = ref(false);
const saving = ref(false);
const error = ref("");
let sequence = 0;
async function load() {
  const current = ++sequence;
  config.value = null;
  selected.value = {};
  error.value = "";
  loading.value = false;
  if (!props.modelValue || !props.warehouseId) return;
  loading.value = true;
  try {
    const result = await getWarehouseReviewConfig(props.warehouseId);
    if (current !== sequence || !props.modelValue) return;
    if (result.code !== 0) throw new Error(result.message);
    config.value = result.data;
    enabled.value = result.data.is_requisition_review_required;
    selected.value = Object.fromEntries(result.data.assignments.map(row => [row.applicant_type_key, row.reviewer_user_id]));
  } catch (reason) {
    if (current === sequence) error.value = getHttpErrorMessage(reason, "仓库审批配置加载失败");
  } finally {
    if (current === sequence) loading.value = false;
  }
}
watch(() => [props.modelValue, props.warehouseId], load, { immediate: true });
async function save() {
  if (!config.value || loading.value || saving.value) return;
  if (enabled.value && config.value.types.some(kind => !selected.value[kind.key]))
    return ElMessage.warning("请为每个前置审批环节指定人员");
  if (enabled.value && config.value.types.some(kind =>
    !kind.users.some(user => user.id === selected.value[kind.key] && user.is_selectable)))
    return ElMessage.warning("请选择各环节中可用的审批账号");
  const current = sequence;
  saving.value = true;
  try {
    const result = await saveWarehouseReviewConfig(props.warehouseId, {
      expected_updated_at: config.value.expected_updated_at,
      is_requisition_review_required: enabled.value,
      assignments: enabled.value ? config.value.types.map(kind => ({ applicant_type_key: kind.key, reviewer_user_id: selected.value[kind.key] })) : [],
    });
    if (current !== sequence) return;
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success("仓库审批配置已保存，对新申请生效");
    emit("update:modelValue", false);
  } catch (reason) {
    if (current === sequence) ElMessage.error(getHttpErrorMessage(reason, "保存失败，请重新加载后核对"));
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-dialog :model-value="modelValue" title="仓库审批配置" width="min(640px, 94vw)"
    :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving"
    @update:model-value="emit('update:modelValue', $event)">
    <div v-loading="loading">
      <el-alert v-if="error" type="error" :title="error" :closable="false" />
      <template v-if="config">
        <p>{{ config.warehouse_name }}</p>
        <el-form label-position="top" :disabled="saving">
          <el-form-item label="启用前置审批">
            <el-switch v-model="enabled" :disabled="!config.types.length && !enabled" />
          </el-form-item>
          <template v-if="enabled">
            <el-form-item v-for="kind in config.types" :key="kind.key" :label="kind.label + '人员'" required>
              <el-select v-model="selected[kind.key]" filterable clearable placeholder="选择指定审批人"
                no-data-text="当前范围内暂无该环节的角色账号" style="width: 100%">
                <el-option v-for="user in kind.users" :key="user.id" :value="user.id" :disabled="!user.is_selectable"
                  :label="[user.department_name, user.display_name, user.is_selectable ? null : '暂不可用'].filter(Boolean).join(' · ')" />
                <el-option v-if="selected[kind.key] && !kind.users.some(user => user.id === selected[kind.key])"
                  :value="selected[kind.key]" label="原指定账号已不在候选名单中，请重新选择" disabled />
              </el-select>
            </el-form-item>
            <p v-if="config.types.some(kind => kind.users.some(user => !user.is_selectable))">
              暂不可用的账号需核对登录和科室状态、物资申领前置审批权限及仓库组织访问范围。调整后可重新加载。
            </p>
          </template>
        </el-form>
        <el-alert type="info" :closable="false" title="仅对本仓库之后的新申请生效。在途申请保留原审批路径；教材库保持关闭即可沿用原有审批和发放。" />
      </template>
    </div>
    <template #footer>
      <div class="erp-form-actions"><div class="erp-form-actions__primary">
        <el-button :disabled="loading || saving" @click="load">重新加载</el-button>
        <el-button :disabled="saving" @click="emit('update:modelValue', false)">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!config || loading" @click="save">保存审批配置</el-button>
      </div></div>
    </template>
  </el-dialog>
</template>
