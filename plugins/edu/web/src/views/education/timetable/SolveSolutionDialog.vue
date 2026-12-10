<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { hasPerms } from "@/utils/auth";
import type { SolveResult } from "@plugins/edu/web/src/api/educationScheduling";
import {
  buildSolveSolution,
  solutionEntries,
  type SolveProblem,
} from "./solveSolutions";

const props = defineProps<{
  modelValue: boolean;
  problem?: SolveProblem;
  diagnostics?: SolveResult["diagnostics"];
}>();
const emit = defineEmits<{
  "update:modelValue": [value: boolean];
  navigate: [];
}>();
const router = useRouter();
const solution = computed(() =>
  props.problem
    ? buildSolveSolution(props.problem, props.diagnostics)
    : undefined,
);
const entries = computed(
  () =>
    solution.value?.entries.filter(
      (label) => label === "课表编制" || hasPerms("education:list"),
    ) || [],
);

async function navigate(label: string) {
  const path = solutionEntries[label];
  if (!path) return;
  if (router.currentRoute.value.path !== path) {
    const failure = await router.push(path);
    if (failure) return;
  }
  emit("update:modelValue", false);
  emit("navigate");
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    title="排课解决方案"
    width="min(880px, 94vw)"
    top="6vh"
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="problem && solution" class="solution-content">
      <header class="course-summary">
        <div class="course-summary__title">
          <span class="section-eyebrow">当前开课计划</span>
          <h3>{{ problem.course_name || "未排课程" }}</h3>
        </div>
        <div class="course-summary__meta">
          <span v-if="problem.class_name" class="course-class">{{
            problem.class_name
          }}</span>
          <span class="offering-number">{{ problem.offering_no }}</span>
        </div>
      </header>

      <section class="problem-card" aria-label="未排原因">
        <span class="problem-card__icon" aria-hidden="true">!</span>
        <div>
          <h4>{{ problem.reason }}</h4>
          <p>{{ solution.explanation }}</p>
        </div>
      </section>

      <section class="solution-section" aria-label="建议处理步骤">
        <div class="section-heading">
          <h4>建议这样处理</h4>
          <span>共 {{ solution.steps.length }} 步 · 按顺序检查</span>
        </div>
        <ol class="solution-steps">
          <li
            v-for="(step, index) in solution.steps"
            :key="step"
            class="step-card"
          >
            <span class="step-number" aria-hidden="true">{{ index + 1 }}</span>
            <p>{{ step }}</p>
          </li>
        </ol>
      </section>

      <section
        v-if="solution.clues.length"
        class="clue-section"
        aria-label="重点排查线索"
      >
        <div class="section-heading"><h4>重点排查线索</h4></div>
        <ul class="clue-list">
          <li v-for="clue in solution.clues" :key="clue">{{ clue }}</li>
        </ul>
      </section>

      <details
        v-if="problem.detail || solution.diagnostics.length"
        class="diagnostic-panel"
        open
      >
        <summary>
          <span>本课程试算详情</span>
          <span class="diagnostic-panel__hint">点击收起 / 展开</span>
        </summary>
        <div class="diagnostic-panel__content">
          <p v-if="problem.detail" class="diagnostic-item">
            {{ problem.detail }}
          </p>
          <p
            v-for="issue in solution.diagnostics"
            :key="issue.code + issue.message"
            class="diagnostic-item"
          >
            {{ issue.message }}
          </p>
        </div>
      </details>

      <details
        v-if="solution.generalDiagnostics.length"
        class="diagnostic-panel"
      >
        <summary>
          <span
            >整体资源诊断
            <span class="diagnostic-count">{{
              solution.generalDiagnostics.length
            }}</span></span
          >
          <span class="diagnostic-panel__hint">需结合当前课程核对</span>
        </summary>
        <div class="diagnostic-panel__content">
          <p
            v-for="issue in solution.generalDiagnostics"
            :key="issue.code + issue.message"
            class="diagnostic-item"
          >
            {{ issue.message }}
          </p>
        </div>
      </details>
    </div>
    <template #footer>
      <div class="solution-footer">
        <p v-if="problem && solution" class="solution-footer__hint">
          修改资料并保存后，请返回课表编制重新试算。
        </p>
        <div class="solution-actions">
          <el-button
            v-for="(label, index) in entries"
            :key="label"
            :type="index === 0 ? 'primary' : 'default'"
            @click="navigate(label)"
            >前往{{ label }}</el-button
          >
          <el-button @click="emit('update:modelValue', false)">关闭</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.solution-content {
  display: flex;
  flex-direction: column;
  gap: 22px;
  max-height: 62vh;
  padding: 2px 12px 8px 2px;
  overflow-y: auto;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
  scrollbar-gutter: stable;
}

.course-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--el-border-color-lighter);

  h3 {
    margin: 7px 0 0;
    font-size: 21px;
    font-weight: 650;
    line-height: 1.4;
    color: var(--el-text-color-primary);
  }
}

.section-eyebrow {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.course-summary__meta {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  align-items: flex-end;
  gap: 9px;
  max-width: 50%;
}

.course-class {
  padding: 4px 10px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 6px;
}

.offering-number {
  font-family: var(--el-font-family);
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.problem-card {
  display: flex;
  align-items: flex-start;
  gap: 13px;
  padding: 18px;
  background: var(--el-color-warning-light-9);
  border: 1px solid var(--el-color-warning-light-7);
  border-radius: 10px;

  h4 {
    margin: 0 0 7px;
    font-size: 15px;
    font-weight: 600;
    line-height: 1.6;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 0;
    font-size: 13px;
    line-height: 1.85;
  }
}

.problem-card__icon {
  display: grid;
  flex: 0 0 24px;
  height: 24px;
  margin-top: 1px;
  font-size: 15px;
  font-weight: 700;
  color: var(--el-color-warning);
  background: var(--el-bg-color-overlay);
  border: 1px solid var(--el-color-warning-light-5);
  border-radius: 50%;
  place-items: center;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;

  h4 {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
    color: var(--el-text-color-primary);
  }

  > span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.solution-steps {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.step-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;

  p {
    margin: 0;
    font-size: 13px;
    line-height: 1.85;
  }
}

.step-number {
  display: grid;
  flex: 0 0 25px;
  height: 25px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 7px;
  place-items: center;
}

.clue-list {
  display: grid;
  gap: 10px;
  padding: 14px 18px 14px 32px;
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  background: var(--el-color-info-light-9);
  border-radius: 10px;

  li::marker {
    color: var(--el-color-info);
  }
}

.diagnostic-panel {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;

  summary {
    padding: 14px 16px;
    font-size: 13px;
    font-weight: 500;
    color: var(--el-text-color-primary);
    cursor: pointer;
  }

  &[open] summary {
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
}

.diagnostic-panel__hint {
  float: right;
  margin-left: 12px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.diagnostic-panel__content {
  display: grid;
  gap: 10px;
  padding: 14px 16px;
}

.diagnostic-item {
  padding: 0 0 0 12px;
  margin: 0;
  font-size: 13px;
  line-height: 1.85;
  white-space: pre-wrap;
  border-left: 2px solid var(--el-border-color);
}

.diagnostic-count {
  padding: 1px 6px;
  margin-left: 5px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
  border-radius: 4px;
}

.solution-footer {
  padding-top: 14px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.solution-footer__hint {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  text-align: left;
}

.solution-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  justify-content: flex-end;

  :deep(.el-button + .el-button) {
    margin-left: 0;
  }
}

@media (max-width: 640px) {
  .solution-content {
    gap: 18px;
    max-height: 54vh;
    padding-right: 6px;
  }

  .course-summary {
    align-items: flex-start;
    flex-direction: column;
    gap: 12px;
  }

  .course-summary__meta {
    align-items: flex-start;
    max-width: 100%;
  }

  .solution-steps {
    grid-template-columns: 1fr;
  }

  .section-heading {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }

  .diagnostic-panel__hint {
    display: none;
  }
}
</style>
