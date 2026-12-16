<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { ElDatePickerPanel, type InputInstance } from "element-plus";

type CellValue = string | string[] | number | null;
type CellOption = {
  value: string;
  label: string;
  detail?: string;
  disabled?: boolean;
  color?: string;
};
const props = withDefaults(
  defineProps<{
    value: CellValue;
    label: string;
    kind: "choice" | "person" | "people" | "tags" | "datetime" | "hours";
    options?: CellOption[];
    disabled?: boolean;
    busy?: boolean;
    clearable?: boolean;
    limit?: number;
  }>(),
  {
    options: () => [],
    disabled: false,
    busy: false,
    clearable: false,
    limit: 100,
  },
);
const emit = defineEmits<{ change: [value: CellValue] }>();
const visible = ref(false);
const keyword = ref("");
const draft = ref<CellValue>(null);
const warning = ref("");
const searchInput = ref<InputInstance>();
const hoursInput = ref<{ focus: () => void }>();
const multiple = computed(() => ["people", "tags"].includes(props.kind));
const searchable = computed(() =>
  ["person", "people", "tags"].includes(props.kind),
);
const selectedValues = computed(() =>
  Array.isArray(draft.value) ? draft.value : [],
);
const filteredOptions = computed(() => {
  const options = [...props.options];
  if (multiple.value) {
    for (const value of selectedValues.value) {
      if (!options.some((item) => item.value === value))
        options.push({ value, label: value });
    }
  }
  const query = keyword.value.trim().toLocaleLowerCase();
  return query
    ? options.filter((item) =>
        `${item.label} ${item.detail || ""}`
          .toLocaleLowerCase()
          .includes(query),
      )
    : options;
});
const newTag = computed(() =>
  props.kind === "tags" &&
  keyword.value.trim() &&
  ![
    ...props.options.map((item) => item.value),
    ...selectedValues.value,
  ].includes(keyword.value.trim())
    ? keyword.value.trim()
    : "",
);
const hours = computed({
  get: () => (typeof draft.value === "number" ? draft.value : 0),
  set: (value: number | undefined) => {
    draft.value = value ?? 0;
  },
});
watch(visible, async (open) => {
  if (!open) return;
  draft.value = Array.isArray(props.value) ? [...props.value] : props.value;
  keyword.value = "";
  warning.value = "";
  await nextTick();
  if (searchable.value) searchInput.value?.focus();
  if (props.kind === "hours") hoursInput.value?.focus();
});
watch(
  () => props.disabled || props.busy,
  (disabled) => {
    if (disabled) visible.value = false;
  },
);
function selected(value: string) {
  return multiple.value
    ? selectedValues.value.includes(value)
    : draft.value === value;
}
function unavailable(option: CellOption) {
  return !!option.disabled && !(multiple.value && selected(option.value));
}
function choose(option: CellOption) {
  if (props.disabled || props.busy || unavailable(option)) return;
  if (!multiple.value) {
    draft.value = option.value;
    apply();
    return;
  }
  warning.value = "";
  if (selected(option.value)) {
    draft.value = selectedValues.value.filter(
      (value) => value !== option.value,
    );
  } else if (selectedValues.value.length >= props.limit) {
    warning.value = `最多选择 ${props.limit} 项`;
  } else {
    draft.value = [...selectedValues.value, option.value];
  }
}
function addTag() {
  if (!newTag.value) return;
  if (newTag.value.length > 32) {
    warning.value = "每个标签最多 32 个字符";
    return;
  }
  choose({ value: newTag.value, label: newTag.value });
  if (!warning.value) keyword.value = "";
}
function clear() {
  draft.value = multiple.value ? [] : null;
  if (!multiple.value) apply();
}
function setDate(value: unknown) {
  draft.value = typeof value === "string" && value ? value : null;
}
function apply() {
  if (props.disabled || props.busy) return;
  if (
    props.kind === "hours" &&
    (typeof draft.value !== "number" ||
      !Number.isFinite(draft.value) ||
      draft.value < 0)
  ) {
    warning.value = "请输入有效的非负工时";
    return;
  }
  const normalize = (value: CellValue) =>
    Array.isArray(value) ? [...value].sort() : value;
  const changed =
    JSON.stringify(normalize(draft.value)) !==
    JSON.stringify(normalize(props.value));
  visible.value = false;
  if (changed)
    emit("change", Array.isArray(draft.value) ? [...draft.value] : draft.value);
}
</script>

<template>
  <el-popover
    v-model:visible="visible"
    trigger="click"
    placement="bottom-start"
    :width="kind === 'datetime' ? 350 : kind === 'hours' ? 260 : 300"
    :disabled="disabled || busy"
    :persistent="false"
    :show-arrow="false"
    popper-class="task-cell-popover"
  >
    <template #reference>
      <button
        type="button"
        class="task-cell-trigger"
        :class="{ 'is-open': visible }"
        :disabled="disabled || busy"
        :aria-label="`修改${label}`"
        aria-haspopup="dialog"
        :aria-expanded="visible"
        :title="`点击修改${label}`"
        @click.stop
        @keydown.esc="visible = false"
      >
        <span class="task-cell-display"><slot /></span>
        <span v-if="busy" class="task-cell-spinner" aria-label="正在保存" />
        <span v-else class="task-cell-caret" aria-hidden="true">⌄</span>
      </button>
    </template>
    <div
      v-if="visible"
      class="task-cell-panel"
      role="dialog"
      :aria-label="`修改${label}`"
      @keydown.esc.stop="visible = false"
    >
      <template v-if="!['datetime', 'hours'].includes(kind)">
        <el-input
          v-if="searchable"
          ref="searchInput"
          v-model="keyword"
          :placeholder="
            kind === 'tags' ? '搜索或输入新标签' : '搜索姓名或人员编号'
          "
          clearable
          class="task-cell-search"
          @keydown.enter.prevent="kind === 'tags' && addTag()"
        />
        <div
          class="task-cell-options"
          role="listbox"
          :aria-label="label"
          :aria-multiselectable="multiple"
        >
          <button
            v-if="clearable && !multiple"
            type="button"
            class="task-cell-option task-cell-clear"
            @click="clear"
          >
            {{ kind === "person" ? "未分配" : "清空" }}
          </button>
          <button
            v-if="newTag"
            type="button"
            class="task-cell-option task-cell-create-tag"
            @click="addTag"
          >
            ＋ 新增“{{ newTag }}”
          </button>
          <button
            v-for="option in filteredOptions"
            :key="option.value"
            type="button"
            role="option"
            class="task-cell-option"
            :class="{ 'is-selected': selected(option.value) }"
            :aria-selected="selected(option.value)"
            :disabled="unavailable(option)"
            @click="choose(option)"
          >
            <span
              v-if="option.color"
              class="task-option-dot"
              :style="{ backgroundColor: option.color }"
            />
            <span
              v-else-if="['person', 'people'].includes(kind)"
              class="task-option-avatar"
              >{{ option.label.slice(-2) }}</span
            >
            <span class="task-option-text"
              ><span>{{ option.label }}</span
              ><small v-if="option.detail">{{ option.detail }}</small></span
            >
            <span
              v-if="selected(option.value)"
              class="task-option-check"
              aria-hidden="true"
              >✓</span
            >
          </button>
          <p v-if="!filteredOptions.length && !newTag" class="task-cell-empty">
            暂无可选项
          </p>
        </div>
      </template>
      <ElDatePickerPanel
        v-else-if="kind === 'datetime'"
        :model-value="typeof draft === 'string' ? draft : ''"
        type="datetime"
        value-format="YYYY-MM-DDTHH:mm:ssZ"
        :border="false"
        :show-footer="false"
        @update:model-value="setDate"
      />
      <template v-else
        ><p class="task-hours-label">{{ label }}（小时）</p>
        <el-input-number
          ref="hoursInput"
          v-model="hours"
          :min="0"
          :max="99999999.99"
          :precision="2"
          :step="0.5"
          controls-position="right"
          class="task-hours-input"
          @keydown.enter.prevent="apply"
      /></template>
      <p v-if="warning" class="task-cell-warning" role="alert">{{ warning }}</p>
      <div
        v-if="multiple || ['datetime', 'hours'].includes(kind)"
        class="task-cell-footer"
      >
        <el-button
          v-if="multiple || kind === 'datetime'"
          text
          size="small"
          @click="clear"
          >清空</el-button
        >
        <span class="task-cell-footer-spacer" />
        <el-button size="small" @click="visible = false">取消</el-button
        ><el-button type="primary" size="small" @click="apply">确定</el-button>
      </div>
    </div>
  </el-popover>
</template>

<style scoped>
.task-cell-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-height: 36px;
  padding: 5px 8px;
  border: 0;
  border-radius: 4px;
  color: var(--el-text-color-regular);
  background: transparent;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.task-cell-trigger:hover,
.task-cell-trigger.is-open {
  background: var(--el-fill-color);
}
.task-cell-trigger:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}
.task-cell-trigger:disabled {
  cursor: default;
  opacity: 0.65;
}
.task-cell-display {
  flex: 1;
  min-width: 0;
  overflow: hidden;
}
.task-cell-caret {
  color: var(--el-text-color-placeholder);
  opacity: 0;
}
.task-cell-trigger:hover .task-cell-caret,
.task-cell-trigger:focus-visible .task-cell-caret,
.task-cell-trigger.is-open .task-cell-caret {
  opacity: 1;
}
.task-cell-spinner {
  width: 12px;
  height: 12px;
  border: 2px solid var(--el-color-primary-light-7);
  border-top-color: var(--el-color-primary);
  border-radius: 50%;
  animation: task-cell-spin 0.7s linear infinite;
}
.task-cell-search {
  margin-bottom: 8px;
}
.task-cell-options {
  max-height: 300px;
  overflow-y: auto;
}
.task-cell-option {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 40px;
  padding: 9px 10px;
  border: 0;
  border-radius: 4px;
  color: var(--el-text-color-regular);
  background: transparent;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.task-cell-option:hover {
  background: var(--el-fill-color-light);
}
.task-cell-option.is-selected {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
.task-cell-option:disabled {
  color: var(--el-text-color-disabled);
  cursor: not-allowed;
}
.task-option-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.task-option-avatar {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-8);
  font-size: 11px;
}
.task-option-text {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.task-option-text small {
  display: block;
  margin-top: 2px;
  color: var(--el-text-color-secondary);
  font-size: 11px;
}
.task-option-check {
  margin-left: auto;
  color: var(--el-color-primary);
  font-weight: 600;
}
.task-cell-clear,
.task-cell-empty {
  color: var(--el-text-color-secondary);
}
.task-cell-create-tag {
  color: var(--el-color-primary);
}
.task-cell-empty {
  padding: 12px;
  font-size: 13px;
  text-align: center;
}
.task-cell-footer {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 12px;
  margin-top: 8px;
  border-top: 1px solid var(--el-border-color-lighter);
}
.task-cell-footer :deep(.el-button + .el-button) {
  margin-left: 0;
}
.task-cell-footer-spacer {
  flex: 1;
}
.task-hours-label {
  margin: 0 0 10px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.task-hours-input {
  width: 100%;
}
.task-cell-warning {
  margin: 8px 0;
  color: var(--el-color-danger);
  font-size: 12px;
}
@keyframes task-cell-spin {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .task-cell-spinner {
    animation: none;
  }
}
</style>
