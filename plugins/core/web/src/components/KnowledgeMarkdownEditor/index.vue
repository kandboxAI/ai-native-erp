<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { useResizeObserver } from "@vueuse/core";
import { Marked } from "marked";
import DOMPurify from "dompurify";
import { ElMessage } from "element-plus";
import {
  continueList,
  indentLines,
  mapLines,
  wrapSelection,
  type Selection
} from "./editing";

const props = withDefaults(
  defineProps<{
    modelValue: string;
    disabled?: boolean;
    maxLength?: number;
    height?: string;
  }>(),
  { disabled: false, maxLength: 20000, height: "460px" }
);
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const source = ref<HTMLTextAreaElement>();
const container = ref<HTMLElement>();
const mode = ref("split");
const width = ref(1000);
useResizeObserver(container, entries => {
  width.value = entries[0].contentRect.width;
});
const canSplit = computed(() => width.value >= 760);
const activeMode = computed(() =>
  mode.value === "split" && !canSplit.value ? "edit" : mode.value
);
const lines = computed(() => props.modelValue.split("\n").length);
const parser = new Marked({
  gfm: true,
  breaks: true,
  renderer: {
    checkbox: ({ checked }) => (checked ? "☑ " : "☐ ")
  }
});
// 解析后再清洗，不能把 Markdown 中的 HTML 当作可信的业务页面。
const preview = computed(() =>
  DOMPurify.sanitize(parser.parse(props.modelValue, { async: false }), {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ["style", "form", "input", "button"],
    FORBID_ATTR: ["style"]
  })
);

function selection(): Selection {
  return {
    value: props.modelValue,
    start: source.value?.selectionStart ?? props.modelValue.length,
    end: source.value?.selectionEnd ?? props.modelValue.length
  };
}
async function apply(patch: Selection | null) {
  if (!patch || props.disabled) return;
  if (patch.value.length > props.maxLength)
    return ElMessage.warning(`正文最多 ${props.maxLength} 字`);
  emit("update:modelValue", patch.value);
  await nextTick();
  source.value?.focus({ preventScroll: true });
  source.value?.setSelectionRange(patch.start, patch.end);
}
function wrap(before: string, after = before, placeholder = "文字") {
  void apply(wrapSelection(selection(), before, after, placeholder));
}
function prefix(kind: string) {
  void apply(
    mapLines(selection(), (line, index) => {
      const text = line.replace(
        /^\s*(?:#{1,6} |[-*+] (?:\[[ xX]\] )?|\d+\. |> )/,
        ""
      );
      const marker =
        kind === "ordered"
          ? `${index + 1}. `
          : kind === "list"
            ? "- "
            : kind === "task"
              ? "- [ ] "
              : kind === "quote"
                ? "> "
                : `${kind} `;
      return marker + text;
    })
  );
}
function insert(kind: string) {
  if (kind === "quote") return prefix(kind);
  if (kind === "code") return wrap("\n```\n", "\n```\n", "代码");
  if (kind === "table")
    return wrap("\n| 列一 | 列二 |\n| --- | --- |\n| ", " | 内容 |\n", "内容");
  if (kind === "rule") return wrap("\n\n---\n", "\n", "");
  wrap(
    kind === "image" ? "![" : "[",
    "](https://)",
    kind === "image" ? "图片说明" : "链接文字"
  );
}
function keydown(event: KeyboardEvent) {
  if (props.disabled || event.isComposing) return;
  if ((event.ctrlKey || event.metaKey) && !event.altKey) {
    const key = event.key.toLowerCase();
    if (["b", "i", "k"].includes(key)) {
      event.preventDefault();
      if (key === "k") insert("link");
      else wrap(key === "b" ? "**" : "*");
    }
    return;
  }
  const patch =
    event.key === "Enter" && !event.shiftKey
      ? continueList(selection())
      : event.key === "Tab"
        ? indentLines(selection(), event.shiftKey)
        : null;
  if (patch) {
    event.preventDefault();
    void apply(patch);
  }
}
function input(event: Event) {
  emit("update:modelValue", (event.target as HTMLTextAreaElement).value);
}
function previewLink(event: MouseEvent) {
  const link = (event.target as HTMLElement).closest("a");
  if (!link) return;
  event.preventDefault();
  const href = link.getAttribute("href");
  if (!href) return;
  const url = new URL(href, window.location.href);
  if (["https:", "http:"].includes(url.protocol))
    window.open(url.href, "_blank", "noopener,noreferrer");
}
</script>

<template>
  <div
    ref="container"
    class="markdown-editor"
    :style="{ '--editor-height': height }"
  >
    <div class="editor-toolbar" role="toolbar" aria-label="Markdown 格式与视图">
      <div
        class="format-tools"
        :class="{ 'tools-disabled': activeMode === 'preview' }"
      >
        <el-button-group @mousedown.prevent>
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            title="粗体（Ctrl / ⌘ + B）"
            @click="wrap('**')"
            ><strong>B</strong></el-button
          >
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            title="斜体（Ctrl / ⌘ + I）"
            @click="wrap('*')"
            ><em>I</em></el-button
          >
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            title="删除线"
            @click="wrap('~~')"
            ><s>S</s></el-button
          >
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            title="行内代码"
            @click="wrap('`')"
            >代码</el-button
          >
        </el-button-group>
        <el-dropdown
          :disabled="disabled || activeMode === 'preview'"
          @command="prefix"
        >
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            @mousedown.prevent
            >标题 ▾</el-button
          >
          <template #dropdown
            ><el-dropdown-menu
              ><el-dropdown-item command="#">一级标题</el-dropdown-item
              ><el-dropdown-item command="##">二级标题</el-dropdown-item
              ><el-dropdown-item command="###"
                >三级标题</el-dropdown-item
              ></el-dropdown-menu
            ></template
          >
        </el-dropdown>
        <el-dropdown
          :disabled="disabled || activeMode === 'preview'"
          @command="prefix"
        >
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            @mousedown.prevent
            >列表 ▾</el-button
          >
          <template #dropdown
            ><el-dropdown-menu
              ><el-dropdown-item command="list">无序列表</el-dropdown-item
              ><el-dropdown-item command="ordered">有序列表</el-dropdown-item
              ><el-dropdown-item command="task"
                >任务列表</el-dropdown-item
              ></el-dropdown-menu
            ></template
          >
        </el-dropdown>
        <el-dropdown
          :disabled="disabled || activeMode === 'preview'"
          @command="insert"
        >
          <el-button
            size="small"
            :disabled="disabled || activeMode === 'preview'"
            @mousedown.prevent
            >插入 ▾</el-button
          >
          <template #dropdown
            ><el-dropdown-menu
              ><el-dropdown-item command="link">链接</el-dropdown-item
              ><el-dropdown-item command="image">图片链接</el-dropdown-item
              ><el-dropdown-item command="quote">引用</el-dropdown-item
              ><el-dropdown-item command="code">代码块</el-dropdown-item
              ><el-dropdown-item command="table">表格</el-dropdown-item
              ><el-dropdown-item command="rule"
                >分隔线</el-dropdown-item
              ></el-dropdown-menu
            ></template
          >
        </el-dropdown>
      </div>
      <el-radio-group v-model="mode" size="small" aria-label="编辑器视图">
        <el-radio-button value="edit">编辑</el-radio-button>
        <el-radio-button value="split" :disabled="!canSplit"
          >分屏</el-radio-button
        >
        <el-radio-button value="preview">预览</el-radio-button>
      </el-radio-group>
    </div>
    <div class="editor-panes" :class="{ split: activeMode === 'split' }">
      <textarea
        v-show="activeMode !== 'preview'"
        ref="source"
        :value="modelValue"
        :disabled="disabled"
        :maxlength="maxLength"
        class="markdown-source"
        aria-label="Markdown 正文"
        placeholder="在这里编写 Markdown 正文……"
        spellcheck="false"
        @input="input"
        @keydown="keydown"
      />
      <!-- 预览只使用经过 DOMPurify 清洗的 HTML，不执行原文中的脚本。 -->
      <div
        v-show="activeMode !== 'edit'"
        class="markdown-preview"
        aria-label="Markdown 预览"
        @click="previewLink"
        v-html="preview"
      />
    </div>
    <div class="editor-status">
      <span>{{ modelValue.length }} / {{ maxLength }} 字 · {{ lines }} 行</span
      ><span>Ctrl / ⌘ + B 粗体 · I 斜体 · K 链接</span>
    </div>
  </div>
</template>

<style scoped>
.markdown-editor {
  width: 100%;
  min-width: 0;
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  overflow: hidden;
}
.editor-toolbar,
.format-tools,
.editor-status {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.editor-toolbar {
  padding: 10px;
  justify-content: space-between;
  border-bottom: 1px solid var(--el-border-color);
  background: var(--el-fill-color-light);
}
.editor-panes {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  height: var(--editor-height);
  min-height: 260px;
}
.editor-panes.split {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.markdown-source,
.markdown-preview {
  box-sizing: border-box;
  min-width: 0;
  width: 100%;
  height: 100%;
  padding: 18px;
  overflow: auto;
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
}
.markdown-source {
  border: 0;
  outline: 0;
  resize: none;
  font:
    14px/1.8 ui-monospace,
    SFMono-Regular,
    Consolas,
    monospace;
  tab-size: 2;
}
.markdown-source:focus {
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}
.markdown-source:disabled {
  background: var(--el-disabled-bg-color);
}
.split .markdown-preview {
  border-left: 1px solid var(--el-border-color);
}
.markdown-preview {
  font-size: 14px;
  line-height: 1.8;
  overflow-wrap: anywhere;
}
.markdown-preview :deep(h1),
.markdown-preview :deep(h2),
.markdown-preview :deep(h3) {
  font-weight: 600;
  line-height: 1.4;
  margin: 1em 0 0.6em;
}
.markdown-preview :deep(h1) {
  font-size: 1.8em;
}
.markdown-preview :deep(h2) {
  font-size: 1.5em;
}
.markdown-preview :deep(h3) {
  font-size: 1.25em;
}
.markdown-preview :deep(p),
.markdown-preview :deep(pre),
.markdown-preview :deep(table),
.markdown-preview :deep(ul),
.markdown-preview :deep(ol) {
  margin: 0.8em 0;
}
.markdown-preview :deep(ul) {
  list-style: disc;
  padding-left: 1.8em;
}
.markdown-preview :deep(ol) {
  list-style: decimal;
  padding-left: 1.8em;
}
.markdown-preview :deep(blockquote) {
  border-left: 3px solid var(--el-border-color);
  margin: 1em 0;
  padding-left: 1em;
  color: var(--el-text-color-secondary);
}
.markdown-preview :deep(pre) {
  padding: 12px;
  overflow: auto;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}
.markdown-preview :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  background: var(--el-fill-color-light);
}
.markdown-preview :deep(table) {
  border-collapse: collapse;
  width: 100%;
}
.markdown-preview :deep(th),
.markdown-preview :deep(td) {
  padding: 6px 10px;
  border: 1px solid var(--el-border-color);
  text-align: left;
}
.markdown-preview :deep(a) {
  color: var(--el-color-primary);
  text-decoration: underline;
}
.markdown-preview :deep(img) {
  max-width: 100%;
}
.editor-status {
  padding: 6px 12px;
  justify-content: space-between;
  border-top: 1px solid var(--el-border-color);
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
</style>
