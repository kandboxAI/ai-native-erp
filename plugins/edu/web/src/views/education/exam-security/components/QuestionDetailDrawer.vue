<script setup lang="ts">
import { computed } from "vue";
import {
  difficultyOptions,
  questionStatusOptions,
  questionTypeOptions
} from "@plugins/edu/web/src/views/education/exam-security/mock";
import type { ExamQuestion } from "@plugins/edu/web/src/views/education/exam-security/types";

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    question?: ExamQuestion | null;
    showAnswer?: boolean;
    title?: string;
  }>(),
  { showAnswer: true, title: "试题详情" }
);

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
}>();

const typeLabel = computed(
  () =>
    questionTypeOptions.find(item => item.value === props.question?.type)
      ?.label || "-"
);
const difficultyLabel = computed(
  () =>
    difficultyOptions.find(item => item.value === props.question?.difficulty)
      ?.label || "-"
);
const statusLabel = computed(
  () =>
    questionStatusOptions.find(item => item.value === props.question?.status)
      ?.label || "-"
);
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="title"
    size="680px"
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
    >
    <template v-if="question">
      <el-descriptions :column="3" border class="mb-4">
        <el-descriptions-item label="试题编号">{{
          question.code
        }}</el-descriptions-item>
        <el-descriptions-item label="课程">{{
          question.course
        }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{
          statusLabel
        }}</el-descriptions-item>
        <el-descriptions-item label="题型">{{
          typeLabel
        }}</el-descriptions-item>
        <el-descriptions-item label="难度">{{
          difficultyLabel
        }}</el-descriptions-item>
        <el-descriptions-item label="建议分值"
          >{{ question.score }} 分</el-descriptions-item
        >
        <el-descriptions-item label="章节">{{
          question.chapter
        }}</el-descriptions-item>
        <el-descriptions-item label="知识点">{{
          question.knowledgePoint
        }}</el-descriptions-item>
        <el-descriptions-item label="出题教师">{{
          question.authorName
        }}</el-descriptions-item>
      </el-descriptions>

      <section class="question-block">
        <div class="block-title">题干</div>
        <div class="stem">{{ question.stem }}</div>
        <ol v-if="question.options.length" class="options">
          <li v-for="(option, index) in question.options" :key="index">
            <b>{{ String.fromCharCode(65 + index) }}.</b> {{ option }}
          </li>
        </ol>
      </section>

      <section v-if="showAnswer" class="question-block answer-block">
        <div class="block-title">标准答案</div>
        <div>{{ question.answer.join("；") }}</div>
        <el-divider />
        <div class="block-title">答案解析 / 评分要点</div>
        <div>{{ question.analysis }}</div>
      </section>

      <section class="question-block meta-block">
        <div class="meta-line">
          <span>标签</span>
          <el-tag
            v-for="tag in question.tags"
            :key="tag"
            size="small"
            effect="plain"
          >
            {{ tag }}
          </el-tag>
        </div>
        <div class="meta-line"><span>来源</span>{{ question.source }}</div>
        <div class="meta-line">
          <span>使用情况</span>累计 {{ question.usedCount }} 次；最近使用：{{
            question.lastUsedAt || "暂无"
          }}
        </div>
        <div class="meta-line">
          <span>相似度风险</span>{{ question.similarityRisk }}%
        </div>
      </section>

      <el-alert
        v-if="question.reviewComment"
        :title="question.status === 'rejected' ? '驳回意见' : '审核意见'"
        :type="question.status === 'rejected' ? 'error' : 'success'"
        :closable="false"
        show-icon
      >
        <template #default>
          {{ question.reviewComment }}
          <span v-if="question.reviewerName" class="reviewer">
            —— {{ question.reviewerName }} {{ question.reviewedAt }}
          </span>
        </template>
      </el-alert>
    </template>
  </el-drawer>
</template>

<style scoped>
.question-block {
  padding: 18px;
  margin-bottom: 16px;
  line-height: 1.8;
  color: #334155;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}

.block-title {
  margin-bottom: 8px;
  font-weight: 600;
  color: #0f172a;
}

.stem {
  font-size: 15px;
  color: #111827;
}

.options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 20px;
  padding: 0;
  margin: 14px 0 0;
  list-style: none;
}

.answer-block {
  color: #166534;
  background: #f0fdf4;
  border-color: #bbf7d0;
}

.answer-block :deep(.el-divider) {
  margin: 14px 0;
  border-color: #bbf7d0;
}

.meta-block {
  font-size: 13px;
}

.meta-line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 7px;
}

.meta-line:last-child {
  margin-bottom: 0;
}

.meta-line > span:first-child {
  width: 76px;
  color: #64748b;
}

.reviewer {
  margin-left: 8px;
  color: #64748b;
}
</style>
