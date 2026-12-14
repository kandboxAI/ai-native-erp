<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { getHttpErrorMessage } from "@/utils/http/index";
import { getToken } from "@/utils/auth";
import {
  getDisposalAssigneeOptions,
  type DisposalAssignee,
} from "@plugins/edu/web/src/api/eduAssetDisposal";

const props = withDefaults(
  defineProps<{
    modelValue: string;
    orgId?: string;
    purpose?: "receiver" | "handler";
    permission?: "asset_disposal:create" | "asset_disposal:complete";
  }>(),
  { purpose: "receiver", permission: "asset_disposal:create" },
);
const emit = defineEmits<{
  (event: "update:modelValue", value: string): void;
}>();
const options = ref<DisposalAssignee[]>([]);
const loading = ref(false);
const error = ref("");
let request = 0;
let defaultAttempted = false;
const selected = computed(() =>
  options.value.find((item) => item.id === props.modelValue),
);
async function load(keyword = "") {
  const version = ++request;
  loading.value = true;
  error.value = "";
  try {
    const result = await getDisposalAssigneeOptions({
      org_id: props.orgId,
      purpose: props.purpose,
      permission_key: props.permission,
      keyword,
    });
    if (version !== request) return;
    const previous = selected.value;
    options.value = result.data;
    if (previous && !options.value.some((item) => item.id === previous.id))
      options.value.unshift(previous);
    if (!defaultAttempted && props.purpose === "handler") {
      defaultAttempted = true;
      const current = options.value.find(
        (item) => item.id === getToken()?.userId,
      );
      if (!props.modelValue && current) emit("update:modelValue", current.id);
    }
  } catch (cause) {
    if (version === request)
      error.value = getHttpErrorMessage(cause, "账号加载失败，请重试");
  } finally {
    if (version === request) loading.value = false;
  }
}
watch(
  () => [props.orgId, props.purpose, props.permission],
  (_value, previous) => {
    if (previous) emit("update:modelValue", "");
    options.value = [];
    defaultAttempted = false;
    void load();
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  ++request;
});
</script>

<template>
  <div class="assignee-select">
    <el-select
      :model-value="modelValue"
      filterable
      remote
      :remote-method="load"
      :loading="loading"
      clearable
      :placeholder="
        purpose === 'receiver'
          ? '搜索并选择后勤接收账号'
          : '搜索并选择实际处置经办账号'
      "
      class="w-full"
      @update:model-value="emit('update:modelValue', $event || '')"
    >
      <el-option
        v-for="item in options"
        :key="item.id"
        :value="item.id"
        :label="`${item.name}${item.department_name ? ' · ' + item.department_name : ''}`"
      />
    </el-select>
    <div v-if="error" class="assignee-error">
      {{ error }}
      <el-button link type="primary" @click="load()">重试</el-button>
    </div>
    <div v-else-if="purpose === 'receiver'" class="assignee-hint">
      {{
        selected
          ? `接收部门：${selected.department_name}；设备转为该账号个人保管`
          : "仅显示对资产所属组织有维修处理或报废处置权限、且部门有效的账号"
      }}
    </div>
  </div>
</template>

<style scoped>
.assignee-select,
.w-full {
  width: 100%;
}
.assignee-hint {
  margin-top: 6px;
  color: #8b97a7;
  font-size: 12px;
  line-height: 1.5;
}
.assignee-error {
  margin-top: 6px;
  color: #b94343;
  font-size: 12px;
}
</style>
