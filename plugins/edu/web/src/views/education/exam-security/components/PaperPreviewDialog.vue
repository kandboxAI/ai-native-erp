<script setup lang="ts">
import { computed, ref } from "vue";
import { questionTypeOptions } from "@plugins/edu/web/src/views/education/exam-security/mock";
import type { PrintLayout } from "@plugins/edu/web/src/views/education/exam-security/document";
import type {
  OperatorInfo,
  PaperTask,
  PaperVersion
} from "@plugins/edu/web/src/views/education/exam-security/types";

const props = defineProps<{
  modelValue: boolean;
  task?: PaperTask | null;
  paper?: PaperVersion | null;
  withAnswer: boolean;
  operator: OperatorInfo;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "download"): void;
  (event: "print", layout: PrintLayout): void;
}>();

const printLayout = ref<PrintLayout>("a3-landscape");
const printLayoutOptions: { label: string; value: PrintLayout }[] = [
  { label: "A3 横向（标准试卷·双栏）", value: "a3-landscape" },
  { label: "A4 横向（双栏）", value: "a4-landscape" },
  { label: "A4 纵向（单栏）", value: "a4-portrait" }
];

const title = computed(() =>
  props.paper
    ? `${props.paper.title}${props.withAnswer ? "—答案与解析" : ""}`
    : "试卷预览"
);

const groups = computed(() =>
  questionTypeOptions
    .map(item => ({
      ...item,
      questions:
        props.paper?.questions.filter(
          question => question.type === item.value
        ) || []
    }))
    .filter(item => item.questions.length)
);

const watermark = computed(
  () =>
    `${props.operator.name} · ${props.operator.roleName} · ${props.task?.code || "密卷"}`
);
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="withAnswer ? '答案与解析预览' : '完整试卷预览'"
    width="min(1040px, 92vw)"
    top="4vh"
    destroy-on-close
    class="paper-preview-dialog"
    @update:model-value="emit('update:modelValue', $event)"
    >
    <div v-if="task && paper" class="paper-preview">
      <div class="watermark-layer" aria-hidden="true">
        <span v-for="index in 20" :key="index">{{ watermark }}</span>
      </div>
      <header class="paper-header">
        <h1>{{ title }}</h1>
        <p>密级：内部考试资料　|　试卷指纹：{{ paper.fingerprint }}</p>
      </header>
      <div class="paper-meta">
        <span>课程：{{ task.config.course }}</span>
        <span>考试时间：{{ task.config.duration }} 分钟</span>
        <span>满分：{{ paper.totalScore }} 分</span>
        <span>版本：{{ paper.version }} 卷</span>
      </div>
      <section v-for="(group, sectionIndex) in groups" :key="group.value">
        <h2>
          {{ sectionIndex + 1 }}、{{ group.label }}（共
          {{ group.questions.length }} 题，
          {{
            group.questions.reduce((sum, item) => sum + item.assignedScore, 0)
          }}
          分）
        </h2>
        <article
          v-for="(question, index) in group.questions"
          :key="question.id"
          class="paper-question"
        >
          <div class="stem">
            <b>{{ index + 1 }}.</b> {{ question.stem }}
            <span>（{{ question.assignedScore }} 分）</span>
          </div>
          <ol v-if="question.options.length" class="paper-options">
            <li
              v-for="(option, optionIndex) in question.options"
              :key="optionIndex"
            >
              <b>{{ String.fromCharCode(65 + optionIndex) }}.</b> {{ option }}
            </li>
          </ol>
          <div v-if="withAnswer" class="paper-answer">
            <b>参考答案：</b>{{ question.answer.join("；") }}<br />
            <b>解析与评分要点：</b>{{ question.analysis }}
          </div>
        </article>
      </section>
      <footer>
        本页面包含考试敏感信息，仅限授权人员使用。当前访问已记录安全日志。
      </footer>
    </div>
    <template #footer>
      <div class="dialog-footer">
        <div class="print-settings">
          <span>打印版式</span>
          <el-select v-model="printLayout" class="print-layout-select">
            <el-option
              v-for="item in printLayoutOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <small>系统打印窗口中仍可再次调整</small>
        </div>
        <div class="footer-actions">
          <el-button data-action="neutral" @click="emit('update:modelValue', false)">关闭</el-button>
          <el-button data-action="export" @click="emit('print', printLayout)">浏览器打印</el-button>
          <el-button data-action="export" type="primary" @click="emit('download')">
            {{ withAnswer ? "下载答案与解析" : "下载试卷" }}
          </el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.paper-preview {
  position: relative;
  max-height: 72vh;
  padding: 28px 34px 40px;
  overflow: auto;
  line-height: 1.75;
  color: #1f2937;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.watermark-layer {
  position: absolute;
  inset: 0;
  z-index: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 110px 40px;
  align-content: start;
  padding-top: 80px;
  overflow: hidden;
  color: #334155;
  pointer-events: none;
  opacity: 0.065;
  transform: rotate(-20deg) scale(1.12);
  transform-origin: center;
}

.watermark-layer span {
  white-space: nowrap;
}

.paper-preview > :not(.watermark-layer) {
  position: relative;
  z-index: 1;
}

.paper-header {
  text-align: center;
}

.paper-header h1 {
  margin: 0;
  font-size: 25px;
  color: #111827;
}

.paper-header p {
  margin: 8px 0 20px;
  font-size: 13px;
  color: #64748b;
}

.paper-meta {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-bottom: 20px;
  border: 1px solid #cbd5e1;
}

.paper-meta span {
  padding: 8px 10px;
  border-right: 1px solid #cbd5e1;
}

.paper-meta span:last-child {
  border-right: 0;
}

.paper-preview h2 {
  padding: 7px 12px;
  margin: 22px 0 12px;
  font-size: 17px;
  background: #eff6ff;
  border-left: 4px solid #2563eb;
}

.paper-question {
  margin: 12px 4px 20px;
}

.stem span {
  color: #64748b;
}

.paper-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 5px 20px;
  padding: 0 0 0 20px;
  margin: 7px 0 0;
  list-style: none;
}

.paper-answer {
  padding: 9px 12px;
  margin-top: 8px;
  color: #166534;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 6px;
}

.paper-preview footer {
  padding-top: 12px;
  margin-top: 28px;
  font-size: 12px;
  color: #64748b;
  text-align: center;
  border-top: 1px solid #cbd5e1;
}

.dialog-footer {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.print-settings {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 13px;
  color: #475569;
  text-align: left;
}

.print-settings small {
  color: #94a3b8;
  white-space: nowrap;
}

.print-layout-select {
  width: 228px;
}

.footer-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

@media (width <= 800px) {
  .paper-meta,
  .paper-options {
    grid-template-columns: 1fr;
  }

  .dialog-footer {
    align-items: flex-end;
  }

  .print-settings {
    flex-wrap: wrap;
  }

  .print-settings small {
    display: none;
  }
}
</style>
