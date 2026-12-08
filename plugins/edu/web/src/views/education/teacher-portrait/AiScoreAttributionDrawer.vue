<script setup lang="ts">
import { computed } from "vue";
import { DataAnalysis, MagicStick } from "@element-plus/icons-vue";
import { message } from "@/utils/message";

const assistantName = __PRODUCT_BRANDING__.assistant_name;

type AbilityAttribution = {
  label: string;
  value: number;
  target: number;
  weight: number;
  rawValue: number;
  benchmark: number;
  color: string;
};

const props = defineProps<{
  teacherName: string;
  teacherLevel: string;
  score: number;
  ability: AbilityAttribution[];
  evaluation: number;
  guidance: number;
  trainingHours: number;
  researchPoints: number;
  preparationRate: number;
  peerAverage: number;
  peerGroupLabel: string;
}>();

const emit = defineEmits<{
  generateTask: [];
}>();

const visible = defineModel<boolean>({ default: false });

const totalWeight = computed(
  () => props.ability.reduce((sum, item) => sum + item.weight, 0) || 100
);

const attributionRows = computed(() =>
  props.ability.map(item => ({
    ...item,
    contribution: Number(
      ((item.value * item.weight) / totalWeight.value).toFixed(1)
    ),
    gapImpact: Number(
      (
        (Math.max(0, item.target - item.value) * item.weight) /
        totalWeight.value
      ).toFixed(1)
    )
  }))
);

const primaryGap = computed(
  () => [...attributionRows.value].sort((a, b) => b.gapImpact - a.gapImpact)[0]
);

const validSourceCount = computed(
  () => props.ability.filter(item => item.rawValue > 0).length
);

const scoreLevel = computed(() => {
  if (props.score >= 90) return "综合表现优秀";
  if (props.score >= 80) return "综合表现稳健";
  if (props.score >= 70) return "发展基础良好";
  return "建议制定专项提升计划";
});

function evidenceText(item: AbilityAttribution) {
  if (item.label === "课程设计") {
    return `备课折算得分 ${item.rawValue}（通过率 ${props.preparationRate}%）`;
  }
  if (item.label === "课堂组织") return `课堂评价均分 ${props.evaluation}`;
  if (item.label === "学生指导") return `学生反馈综合分 ${props.guidance}`;
  if (item.label === "教研创新") {
    return `教研成果与任务折算 ${item.rawValue} 分`;
  }
  if (item.label === "数字素养") {
    return `培训与已完成任务折算 ${item.rawValue} 学时`;
  }
  return "业务数据综合折算";
}

function askAssistant() {
  const gap = primaryGap.value;
  const question = gap
    ? `请解释${props.teacherName}综合发展指数 ${props.score} 分的构成，重点分析${gap.label}对得分的影响，并给出可执行的改进路径。`
    : `请解释${props.teacherName}综合发展指数 ${props.score} 分的构成。`;

  if (window.AgentRuntimeWidget?.ask(question)) return;
  message(`${assistantName}正在初始化，请稍后再试`, { type: "warning" });
}

</script>

<template>
  <el-drawer
    v-model="visible"
    class="ai-attribution-drawer"
    size="560px"
    destroy-on-close
  >
    <template #header>
      <div class="drawer-heading">
        <span><DataAnalysis /></span>
        <div>
          <h3>发展指数 AI 归因</h3>
          <p>{{ teacherName }} · {{ teacherLevel }}</p>
        </div>
      </div>
    </template>

    <section class="score-overview">
      <div class="score-value">
        <strong>{{ score }}</strong>
        <span>综合发展指数</span>
      </div>
      <div class="score-conclusion">
        <span>AI 结论</span>
        <strong>{{ scoreLevel }}</strong>
        <p v-if="primaryGap">
          {{ primaryGap.label }}对当前指数影响最大，距岗位目标仍有
          {{ Math.max(0, primaryGap.target - primaryGap.value) }} 分差距。
        </p>
      </div>
    </section>

    <div class="source-status">
      <span>模型按当前启用维度加权计算</span>
      <strong
        >{{ validSourceCount }}/{{ ability.length }} 个数据源已有记录</strong
      >
    </div>

    <div class="ai-context-grid">
      <div>
        <span>AI 数据新鲜度</span>
        <strong>本学期记录 · 09-09 更新</strong>
      </div>
      <div>
        <span>{{ peerGroupLabel }}对比</span>
        <strong
          >{{ peerAverage }} 分
          <em :class="{ above: score >= peerAverage }">
            {{ score >= peerAverage ? "高于" : "低于" }}均值
            {{ Math.abs(score - peerAverage) }} 分
          </em></strong
        >
      </div>
    </div>

    <section class="attribution-section">
      <div class="section-heading">
        <h4>得分构成</h4>
        <span>贡献分 = 维度得分 × 权重</span>
      </div>
      <div class="attribution-list">
        <article
          v-for="item in attributionRows"
          :key="item.label"
          class="attribution-item"
          :class="{
            weak: item.gapImpact === primaryGap?.gapImpact && item.gapImpact > 0
          }"
        >
          <div class="attribution-main">
            <i :style="{ backgroundColor: item.color }" />
            <strong>{{ item.label }}</strong>
            <span>当前 {{ item.value }}</span>
            <span>权重 {{ item.weight }}%</span>
            <b>{{ item.contribution }} 贡献分</b>
          </div>
          <el-progress
            :percentage="item.value"
            :show-text="false"
            :stroke-width="6"
            :color="item.color"
          />
          <div class="attribution-note">
            <span>{{ evidenceText(item) }}</span>
            <em v-if="item.gapImpact > 0"
              >未达标影响 {{ item.gapImpact }} 分</em
            >
            <em v-else class="met">已达岗位目标</em>
          </div>
        </article>
      </div>
    </section>

    <section v-if="primaryGap" class="next-action">
      <span><MagicStick /></span>
      <div>
        <small>{{ assistantName }}建议</small>
        <strong>先将{{ primaryGap.label }}纳入下一个成长周期</strong>
        <p>完成对应成长任务后，系统将在下次定时评估中重新计算影响。</p>
      </div>
    </section>

    <template #footer>
      <div class="drawer-actions">
        <el-button data-action="primary" @click="askAssistant">与{{ assistantName }}分析</el-button>
        <el-button data-action="primary" type="primary" @click="emit('generateTask')">
          生成提升任务
        </el-button>
      </div>
    </template>
  </el-drawer>
</template>

<style lang="scss" scoped>
.drawer-heading {
  display: flex;
  gap: 12px;
  align-items: center;
}

.drawer-heading > span {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  color: #fff;
  background: linear-gradient(135deg, #1f66aa, #5a9ddb);
  border-radius: 12px;
}

.drawer-heading svg {
  width: 19px;
  height: 19px;
}

.drawer-heading h3 {
  margin: 0;
  font-size: 17px;
  color: #173f67;
}

.drawer-heading p {
  margin: 4px 0 0;
  font-size: 12px;
  color: #8a9aad;
}

.score-overview {
  display: grid;
  grid-template-columns: 128px 1fr;
  gap: 20px;
  align-items: center;
  padding: 20px;
  background: linear-gradient(120deg, #edf6ff, #f8fbff);
  border: 1px solid #dfeaf6;
  border-radius: 14px;
}

.score-value {
  display: grid;
  place-items: center;
  min-height: 105px;
  text-align: center;
  background: #fff;
  border: 1px solid #dfebf7;
  border-radius: 12px;
  box-shadow: 0 7px 18px rgb(38 98 158 / 7%);
}

.score-value strong {
  font-size: 34px;
  line-height: 1;
  color: #2468a8;
}

.score-value span {
  font-size: 11px;
  color: #8b9bad;
}

.score-conclusion > span {
  font-size: 11px;
  color: #7390ac;
}

.score-conclusion > strong {
  display: block;
  margin-top: 5px;
  font-size: 16px;
  color: #244b71;
}

.score-conclusion p {
  margin: 7px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: #73879d;
}

.source-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 3px 0;
  font-size: 11px;
  color: #91a0b2;
}

.source-status strong {
  color: #4f7698;
}

.ai-context-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 10px;
}

.ai-context-grid > div {
  display: grid;
  gap: 5px;
  padding: 11px 13px;
  background: #fbfcfe;
  border: 1px solid #e7eef6;
  border-radius: 9px;
}

.ai-context-grid span {
  font-size: 11px;
  color: #8c9daf;
}

.ai-context-grid strong {
  font-size: 12px;
  color: #456888;
}

.ai-context-grid em {
  margin-left: 4px;
  font-size: 10px;
  font-style: normal;
  color: #d18b27;
}

.ai-context-grid em.above {
  color: #2a9977;
}

.attribution-section {
  margin-top: 24px;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.section-heading h4 {
  margin: 0;
  font-size: 15px;
  color: #244868;
}

.section-heading span {
  font-size: 11px;
  color: #99a6b6;
}

.attribution-list {
  display: grid;
  gap: 10px;
  margin-top: 12px;
}

.attribution-item {
  padding: 13px 14px;
  background: #fbfcfe;
  border: 1px solid #e8eef5;
  border-radius: 10px;
}

.attribution-item.weak {
  background: #fffaf2;
  border-color: #f3dfbf;
}

.attribution-main {
  display: grid;
  grid-template-columns: 8px minmax(90px, 1fr) auto auto auto;
  gap: 8px;
  align-items: center;
  margin-bottom: 9px;
}

.attribution-main i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.attribution-main strong {
  font-size: 13px;
  color: #3d5873;
}

.attribution-main span {
  font-size: 11px;
  color: #8797a9;
}

.attribution-main b {
  font-size: 11px;
  color: #2f6ea9;
}

.attribution-note {
  display: flex;
  justify-content: space-between;
  margin-top: 7px;
  font-size: 11px;
  color: #91a0b1;
}

.attribution-note em {
  font-style: normal;
  color: #d1811c;
}

.attribution-note em.met {
  color: #299775;
}

.next-action {
  display: flex;
  gap: 11px;
  padding: 15px;
  margin-top: 22px;
  background: #f2f7fc;
  border-radius: 11px;
}

.next-action > span {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  color: #2872b7;
  background: #fff;
  border-radius: 10px;
}

.next-action svg {
  width: 17px;
  height: 17px;
}

.next-action small,
.next-action strong {
  display: block;
}

.next-action small {
  margin-bottom: 4px;
  color: #7f93a8;
}

.next-action strong {
  font-size: 13px;
  color: #3b5b79;
}

.next-action p {
  margin: 5px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: #8c9bac;
}

.drawer-actions {
  display: flex;
  justify-content: flex-end;
}

@media (width <= 620px) {
  .score-overview {
    grid-template-columns: 1fr;
  }

  .ai-context-grid {
    grid-template-columns: 1fr;
  }

  .source-status,
  .section-heading,
  .attribution-note {
    flex-direction: column;
    gap: 5px;
    align-items: flex-start;
  }

  .attribution-main {
    grid-template-columns: 8px 1fr auto;
  }

  .attribution-main span {
    display: none;
  }
}
</style>
