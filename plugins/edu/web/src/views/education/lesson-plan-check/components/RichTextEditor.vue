<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef } from "vue";
import { Editor, Toolbar } from "@wangeditor/editor-for-vue";
import "@wangeditor/editor/dist/css/style.css";

defineOptions({ name: "LessonPlanRichTextEditor" });

const props = withDefaults(
  defineProps<{
    modelValue: string;
    height?: number;
    placeholder?: string;
  }>(),
  {
    height: 360,
    placeholder: "请输入教学流程，可使用红字、加粗、下划线或黄色高亮标注重点"
  }
);

const emit = defineEmits<{
  (event: "update:modelValue", value: string): void;
}>();

const editorRef = shallowRef();
const html = computed({
  get: () => props.modelValue,
  set: value => emit("update:modelValue", value)
});
const toolbarConfig: any = {
  excludeKeys: [
    "fullScreen",
    "insertVideo",
    "uploadVideo",
    "insertImage",
    "uploadImage"
  ]
};
const editorConfig: any = { placeholder: props.placeholder };

function handleCreated(editor: unknown) {
  editorRef.value = editor;
}

onBeforeUnmount(() => {
  editorRef.value?.destroy?.();
});
</script>

<template>
  <div class="lesson-editor">
    <Toolbar
      :editor="editorRef"
      :default-config="toolbarConfig"
      mode="default"
      class="lesson-editor__toolbar"
    />
    <Editor
      v-model="html"
      :default-config="editorConfig"
      mode="default"
      :style="{ height: `${height}px`, overflowY: 'auto' }"
      @on-created="handleCreated"
    />
  </div>
</template>

<style scoped>
.lesson-editor {
  overflow: hidden;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
}

.lesson-editor__toolbar {
  border-bottom: 1px solid var(--el-border-color);
}

.lesson-editor :deep(.w-e-text-container) {
  background: var(--el-bg-color);
}
</style>
