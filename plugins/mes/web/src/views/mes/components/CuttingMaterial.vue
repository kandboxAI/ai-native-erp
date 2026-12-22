<script setup lang="ts">
import { ref } from "vue";
import { getMesProductOptions } from "@plugins/mes/web/src/api/mes";

const props = defineProps<{
  modelValue?: string | null;
  defaultMaterial?: string | null;
  productId: string;
  disabled: boolean;
}>();
const emit = defineEmits<{ "update:modelValue": [value: string | null] }>();
const failed = ref(false);
let request = 0;

async function suggest(
  text: string,
  done: (items: { value: string }[]) => void,
) {
  const current = ++request;
  failed.value = false;
  const keyword = text.trim();
  if (props.disabled || keyword.length > 128) return done([]);
  try {
    const options = await getMesProductOptions(keyword);
    if (current !== request) return;
    // 工序只记录材料名称，同名不同规格的档案留到采购时匹配。
    const names = new Set(
      options
        .filter((item) => item.value !== props.productId)
        .map((item) => item.item_name.trim())
        .filter(Boolean),
    );
    done([...names].map((value) => ({ value })));
  } catch {
    if (current !== request) return;
    failed.value = true;
    done([]);
  }
}
</script>

<template>
  <el-autocomplete
    :model-value="modelValue ?? defaultMaterial ?? ''"
    :disabled="disabled"
    :fetch-suggestions="suggest"
    :maxlength="256"
    clearable
    placeholder="搜索名称或编号，也可直接输入材料"
    style="width: 100%"
    @update:model-value="emit('update:modelValue', String($event))"
    @blur="emit('update:modelValue', modelValue?.trim() || null)"
    @clear="emit('update:modelValue', null)"
  />
  <small v-if="failed" role="status">物料查询失败，仍可手动输入材料名称</small>
</template>
