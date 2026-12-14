<script setup lang="ts">
import type { LessonPlan } from "@plugins/edu/web/src/views/education/lesson-plan-check/mock";

defineOptions({ name: "LessonPlanSheet" });

defineProps<{
  plan: LessonPlan;
}>();
</script>

<template>
  <article class="lesson-sheet">
    <el-alert
      title="原型演示：本页包含尚未接入后端的区域，示例记录不代表真实业务数据。"
      type="warning"
      :closable="false"
      show-icon
      class="mb-4"
    />
    <header class="sheet-header">
      <h1>课程教案</h1>
      <div class="sheet-meta">
        <span>{{ plan.schoolYear }} · {{ plan.term }}</span>
        <span>{{ plan.teacherName }} · {{ plan.courseName }}</span>
      </div>
    </header>

    <table class="lesson-table">
      <colgroup>
        <col class="label-column" />
        <col />
        <col />
        <col />
        <col class="label-column" />
        <col class="hour-column" />
      </colgroup>
      <tbody>
        <tr>
          <th>课题</th>
          <td colspan="3" class="topic-cell">{{ plan.topic || "—" }}</td>
          <th>课时</th>
          <td>{{ plan.hourText || "—" }}</td>
        </tr>
        <tr>
          <th>授课信息</th>
          <td colspan="5">
            {{ plan.classNames.join("、") }} · {{ plan.lessonDate }}
            {{ plan.weekday }} · {{ plan.sectionText }} · {{ plan.lessonType }}
          </td>
        </tr>
        <tr>
          <th>教学目标</th>
          <td colspan="5" class="multiline">{{ plan.objectives || "—" }}</td>
        </tr>
        <tr>
          <th>教学重点</th>
          <td colspan="5" class="multiline">{{ plan.keyPoints || "—" }}</td>
        </tr>
        <tr>
          <th>教学难点</th>
          <td colspan="5" class="multiline">{{ plan.difficulties || "—" }}</td>
        </tr>
        <tr>
          <th>教学方法</th>
          <td colspan="5">{{ plan.methods || "—" }}</td>
        </tr>
        <tr>
          <th class="vertical-title">教学流程设计</th>
          <td colspan="5" class="process-cell">
            <div
              v-if="plan.processHtml"
              class="process-html"
              v-html="plan.processHtml"
            />
            <span v-else>—</span>
          </td>
        </tr>
        <tr>
          <th>作业布置</th>
          <td colspan="5" class="multiline homework-cell">
            {{ plan.homework || "—" }}
          </td>
        </tr>
        <tr>
          <th>教学后记</th>
          <td colspan="5" class="reflection-cell">
            {{ plan.reflection || "未授课程暂不要求填写" }}
          </td>
        </tr>
      </tbody>
    </table>
    <footer class="sheet-footer">
      <span>教材章节：{{ plan.textbook || "—" }}</span>
      <span>教案编号：{{ plan.id }}</span>
    </footer>
  </article>
</template>

<style scoped>
.lesson-sheet {
  box-sizing: border-box;
  width: min(100%, 794px);
  min-height: 1050px;
  padding: 42px 46px;
  margin: 0 auto;
  color: #202020;
  background: #fff;
  border: 1px solid #d6d9df;
  box-shadow: 0 12px 35px rgb(31 45 61 / 10%);
}

.sheet-header h1 {
  margin: 0;
  font-family: SimSun, "宋体", serif;
  font-size: 25px;
  font-weight: 600;
  text-align: center;
  letter-spacing: 7px;
}

.sheet-meta {
  display: flex;
  justify-content: space-between;
  margin: 18px 2px 8px;
  font-size: 12px;
  color: #555;
}

.lesson-table {
  width: 100%;
  font-family: SimSun, "宋体", serif;
  font-size: 15px;
  line-height: 1.75;
  table-layout: fixed;
  border-collapse: collapse;
}

.lesson-table th,
.lesson-table td {
  padding: 9px 12px;
  vertical-align: top;
  border: 1px solid #333;
}

.lesson-table th {
  font-weight: 600;
  vertical-align: middle;
  text-align: center;
}

.label-column {
  width: 72px;
}

.hour-column {
  width: 108px;
}

.topic-cell {
  font-size: 18px;
  text-align: center;
}

.multiline {
  min-height: 70px;
  white-space: pre-line;
}

.vertical-title {
  width: 42px !important;
  line-height: 2.2;
}

.process-cell {
  min-height: 520px;
  padding: 18px 22px !important;
}

.process-html :deep(h3) {
  margin: 12px 0 6px;
  font-family: SimSun, "宋体", serif;
  font-size: 16px;
}

.process-html :deep(p) {
  margin: 7px 0;
  text-indent: 2em;
}

.reflection-cell {
  min-height: 90px;
  white-space: pre-line;
}

.sheet-footer {
  display: flex;
  justify-content: space-between;
  margin-top: 10px;
  font-size: 12px;
  color: #666;
}

@media print {
  .lesson-sheet {
    width: 190mm;
    min-height: auto;
    padding: 0;
    margin: 0 auto;
    border: 0;
    box-shadow: none;
  }

  .lesson-table {
    font-size: 10.5pt;
  }

  .lesson-table tr {
    break-inside: avoid;
  }

  .process-cell {
    min-height: 0;
  }
}
</style>
