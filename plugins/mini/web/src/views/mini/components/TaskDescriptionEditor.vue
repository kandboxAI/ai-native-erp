<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { useEventListener } from "@vueuse/core";
import { Editor, Toolbar } from "@wangeditor/editor-for-vue";
import type { IDomEditor, IToolbarConfig } from "@wangeditor/editor";
import "@wangeditor/editor/dist/css/style.css";
import {
  reportHtml as richTextHtml,
  reportText as richTextText,
} from "./dailyReportContent";

const props = defineProps<{ modelValue: string | null; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: string | null] }>();
const root = ref<HTMLElement>();
const editorRef = shallowRef<IDomEditor>();
const focused = ref(false);
const html = ref(richTextHtml(props.modelValue));
let lastHtml = "";
const toolbarConfig: Partial<IToolbarConfig> = {
  toolbarKeys: [
    "undo",
    "redo",
    "|",
    "headerSelect",
    "fontSize",
    "|",
    "bold",
    "italic",
    "underline",
    "through",
    "color",
    "bgColor",
    "clearStyle",
    "|",
    "bulletedList",
    "numberedList",
    "justifyLeft",
    "justifyCenter",
    "justifyRight",
    "indent",
    "delIndent",
    "blockquote",
  ],
};
function created(editor: IDomEditor) {
  editorRef.value = editor;
  lastHtml = editor.getHtml();
  html.value = lastHtml;
  if (props.disabled) editor.disable();
}
function changed(editor: IDomEditor) {
  if (editor !== editorRef.value) return;
  const value = editor.getHtml();
  if (value === lastHtml) return;
  lastHtml = value;
  html.value = value;
  emit("update:modelValue", richTextText(value) ? richTextHtml(value) : null);
}
watch(
  () => props.modelValue,
  (value) => {
    const normalized = richTextHtml(value);
    if (normalized !== richTextHtml(html.value)) {
      lastHtml = normalized;
      html.value = normalized;
    }
  },
);
watch(
  () => props.disabled,
  (value) => {
    if (value) editorRef.value?.disable();
    else editorRef.value?.enable();
  },
  { flush: "sync" },
);
function hideOutside(event: Event) {
  if (!(event.target instanceof Node) || !root.value?.contains(event.target))
    focused.value = false;
}
useEventListener(document, "click", hideOutside);
useEventListener(document, "keyup", (event) => {
  if (event.key === "Tab") hideOutside(event);
});
function paste(
  editor: IDomEditor,
  event: ClipboardEvent,
  callback: (allow: boolean) => void,
) {
  event.preventDefault();
  callback(false);
  const clipboard = event.clipboardData;
  const content = clipboard?.getData("text/html");
  const text = clipboard?.getData("text/plain");
  if (content || text)
    editor.dangerouslyInsertHtml(
      richTextHtml(content || text, Boolean(content)),
    );
}
onBeforeUnmount(() => editorRef.value?.destroy());
</script>

<template>
  <div
    ref="root"
    class="task-description-input"
    :class="{ 'is-disabled': disabled }"
  >
    <Toolbar
      v-if="editorRef"
      v-show="focused"
      class="task-description-toolbar"
      :editor="editorRef"
      :default-config="toolbarConfig"
      mode="default"
    />
    <div class="task-description-content">
      <Editor
        :model-value="html"
        :default-config="{
          placeholder: '工作内容、交付物和验收要求',
          maxLength: 10000,
          autoFocus: false,
          hoverbarKeys: {},
        }"
        mode="default"
        @on-created="created"
        @on-change="changed"
        @on-focus="focused = true"
        @click="focused = true"
        @custom-paste="paste"
      />
    </div>
  </div>
</template>

<style scoped>
.task-description-input {
  width: 100%;
  min-width: 0;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  font-size: 14px;
  line-height: 1.5;
  --w-e-toolbar-bg-color: var(--el-bg-color);
  --w-e-toolbar-color: var(--el-text-color-primary);
  --w-e-toolbar-active-bg-color: var(--el-fill-color);
  --w-e-textarea-bg-color: var(--el-bg-color);
  --w-e-textarea-color: var(--el-text-color-primary);
  --w-e-textarea-border-color: var(--el-border-color);
}
.task-description-input:focus-within {
  border-color: var(--el-color-primary);
}
.task-description-input.is-disabled {
  opacity: 0.6;
  pointer-events: none;
}
.task-description-toolbar {
  border-bottom: 1px solid var(--el-border-color);
}
.task-description-content {
  height: 200px;
}
.task-description-content :deep(.w-e-text-container [data-slate-editor]) {
  border-top: 0;
  padding: 10px 12px;
  overflow-wrap: anywhere;
}
.task-description-content :deep(.w-e-text-container [data-slate-editor] p) {
  margin: 0 0 4px;
  line-height: 1.5;
}
.task-description-content :deep(.w-e-text-placeholder) {
  top: 10px;
  left: 12px;
  font-style: normal;
  line-height: 1.5;
}
</style>
