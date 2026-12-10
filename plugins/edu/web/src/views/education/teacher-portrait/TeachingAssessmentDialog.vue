<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import {
  getTeachingAssessment,
  recommendTeachingAssessment,
  saveTeachingAssessment,
  type AssessmentEvidence,
  type AssessmentRecommendation,
  type AssessmentRecord,
  type AssessmentScoreKey
} from "@plugins/edu/web/src/api/educationTeachingAssessment";

const props = defineProps<{ teacherId: string; teacherName: string; initialMonth?: string; teacherOptions?: { id: string; full_name: string }[] }>();
const emit = defineEmits<{ saved: []; selectTeacher: [id: string] }>();
const visible = defineModel<boolean>({ required: true });
const month = ref(props.initialMonth || dayjs().format("YYYY-MM-01"));
watch(() => [visible.value, props.initialMonth] as const, ([open, initialMonth], [previousOpen]) => {
  if (open && !previousOpen && initialMonth) month.value = initialMonth;
});
const groups: { title: string; items: { key: AssessmentScoreKey; label: string; max: number }[] }[] = [
  { title: "师德与德育（10 分）", items: [
    { key: "ethics_score", label: "师德师风", max: 5 },
    { key: "moral_education_score", label: "德育工作", max: 5 }
  ] },
  { title: "出勤（10 分）", items: [{ key: "attendance_score", label: "出勤", max: 10 }] },
  { title: "教学常规（25 分）", items: [
    { key: "planning_score", label: "教学计划与总结", max: 2 },
    { key: "preparation_score", label: "备课", max: 5 },
    { key: "classroom_score", label: "上课（实训）", max: 10 },
    { key: "assignment_score", label: "作业批改", max: 5 },
    { key: "research_score", label: "教研活动", max: 3 }
  ] },
  { title: "教学反馈（10 分）", items: [{ key: "feedback_score", label: "教学反馈", max: 10 }] }
];
const items = groups.flatMap(group => group.items);
const scores = ref<Partial<Record<AssessmentScoreKey, number | null>>>({});
const emptyEvidence = (): AssessmentEvidence => ({
  ethics: null,
  moral_education_violations: null,
  planning: null,
  preparation: null,
  assignment_grade: null,
  research: null,
  feedback_percentage: null
});
const evidence = ref<AssessmentEvidence>(emptyEvidence());
const note = ref("");
const record = ref<AssessmentRecord | null>(null);
const history = ref<Pick<AssessmentRecord, "evaluation_month" | "total_score" | "updated_at">[]>([]);
const recommendation = ref<AssessmentRecommendation | null>(null);
const savedBasis = ref(false);
const evidenceChanged = ref(false);
const loading = ref(false);
const recommending = ref(false);
const saving = ref(false);
const loadError = ref("");
const actionError = ref("");
let requestVersion = 0;

const references = computed(() => recommendation.value?.references);
const finalScores = computed(() => {
  const result = {} as Record<AssessmentScoreKey, number>;
  for (const { key, max } of items) {
    const value = scores.value[key];
    if (value == null || !Number.isFinite(value) || value < 0 || value > max)
      return null;
    result[key] = value;
  }
  return result;
});
const total = computed(() => {
  const values = finalScores.value;
  return values ? Object.values(values).reduce((sum, score) => sum + score, 0).toFixed(2) : "—";
});

function applyRecord(value: AssessmentRecord | null) {
  record.value = value;
  scores.value = value ? Object.fromEntries(
    items.map(({ key }) => [key, Number(value.scores[key])])
  ) : {};
  evidence.value = value ? {
    ...value.evidence,
    research: value.evidence.research && {
      ...value.evidence.research,
      sharing_points: Number(value.evidence.research.sharing_points),
      demonstration_points: Number(value.evidence.research.demonstration_points)
    },
    feedback_percentage: value.evidence.feedback_percentage == null
      ? null : Number(value.evidence.feedback_percentage)
  } : emptyEvidence();
  note.value = value?.note ?? "";
}

async function load() {
  if (!visible.value || !props.teacherId || !month.value) return;
  const request = ++requestVersion;
  loading.value = true;
  loadError.value = "";
  actionError.value = "";
  recommending.value = false;
  recommendation.value = null;
  applyRecord(null);
  try {
    const { data } = await getTeachingAssessment(props.teacherId, month.value);
    if (request !== requestVersion) return;
    applyRecord(data.record);
    history.value = data.history;
    recommendation.value = data.record
      ? { ...data.recommendation, suggestions: data.record.recommendation.suggestions }
      : data.recommendation;
    savedBasis.value = Boolean(data.record);
    evidenceChanged.value = false;
  } catch (error) {
    if (request === requestVersion) loadError.value = getHttpErrorMessage(error, "读取考核记录失败");
  } finally {
    if (request === requestVersion) loading.value = false;
  }
}

watch([visible, () => props.teacherId, month], ([open, teacher], [, previousTeacher]) => {
  if (teacher !== previousTeacher || !open) history.value = [];
  if (!open) {
    requestVersion++;
    return;
  }
  if (!teacher) {
    requestVersion++;
    applyRecord(null);
    recommendation.value = null;
    loadError.value = "";
    loading.value = false;
    return;
  }
  void load();
}, { immediate: true });
watch(evidence, () => {
  evidenceChanged.value = true;
  if (recommending.value) {
    requestVersion++;
    recommending.value = false;
  }
}, { deep: true, flush: "sync" });

function openEvidence(key: "ethics" | "planning" | "preparation" | "research", enabled: boolean) {
  const initial = {
    ethics: { violations: 0, unfinished_assignments: 0, has_illegal_conduct: false },
    planning: { late_or_unqualified: 0, missing_over_one_week: 0 },
    preparation: {
      required_count: null, completed_count: null, missing_in_class: false,
      ghostwritten: false, poor_quality: false, progress_violations: 0, meets_a_requirements: false
    },
    research: { sharing_count: 0, sharing_points: 0, demonstration_count: 0, demonstration_points: 0 }
  };
  switch (key) {
    case "ethics": evidence.value.ethics = enabled ? initial.ethics : null; break;
    case "planning": evidence.value.planning = enabled ? initial.planning : null; break;
    case "preparation": evidence.value.preparation = enabled ? initial.preparation : null; break;
    case "research": evidence.value.research = enabled ? initial.research : null; break;
  }
}

async function preview() {
  const request = requestVersion;
  recommending.value = true;
  actionError.value = "";
  try {
    const { data } = await recommendTeachingAssessment(props.teacherId, month.value, evidence.value);
    if (request !== requestVersion) return;
    recommendation.value = data;
    evidenceChanged.value = false;
    savedBasis.value = false;
  } catch (error) {
    if (request === requestVersion) actionError.value = getHttpErrorMessage(error, "计算建议分失败，请检查填报依据");
  } finally {
    if (request === requestVersion) recommending.value = false;
  }
}

async function save() {
  if (!finalScores.value || saving.value) return;
  const request = requestVersion;
  saving.value = true;
  actionError.value = "";
  try {
    const { data } = await saveTeachingAssessment(props.teacherId, {
      evaluation_month: month.value,
      version_no: record.value?.version_no ?? 0,
      scores: finalScores.value,
      evidence: evidence.value,
      note: note.value
    });
    if (request !== requestVersion) return;
    applyRecord(data);
    recommendation.value = data.recommendation;
    evidenceChanged.value = false;
    savedBasis.value = true;
    history.value = [data, ...history.value.filter(row => row.evaluation_month !== data.evaluation_month)]
      .sort((left, right) => right.evaluation_month.localeCompare(left.evaluation_month));
    message("考核分数已保存", { type: "success" });
    emit("saved");
  } catch (error) {
    if (request === requestVersion) actionError.value = getHttpErrorMessage(error, "保存考核分数失败");
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="teacherName ? `教学常规考核 · ${teacherName}` : '教学常规考核'"
    width="min(960px, 96vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    append-to-body
  >
    <div class="assessment-content">
    <p class="assessment-intro">根据业务数据和已核实依据生成建议，最终分数由教务处逐项核定。</p>
    <div class="assessment-toolbar">
      <label v-if="teacherOptions">考核教师
        <el-select :model-value="teacherId" filterable clearable placeholder="搜索并选择教师" :disabled="saving" @change="emit('selectTeacher', $event || '')">
          <el-option v-for="teacher in teacherOptions" :key="teacher.id" :label="teacher.full_name" :value="teacher.id" />
        </el-select>
      </label>
      <label>考核月份
        <el-date-picker v-model="month" type="month" format="YYYY 年 MM 月" value-format="YYYY-MM-01"
          :clearable="false" :disabled="saving"
          :disabled-date="(value: Date) => dayjs(value).isAfter(dayjs(), 'month')" />
      </label>
      <el-select :model-value="record?.evaluation_month" placeholder="查看历史考核" aria-label="查看历史考核"
        :disabled="saving || !history.length" @change="month = $event">
        <el-option v-for="row in history" :key="row.evaluation_month" :value="row.evaluation_month"
          :label="`${row.evaluation_month.slice(0, 7)} · ${Number(row.total_score).toFixed(2)} 分`" />
      </el-select>
      <el-button :disabled="!teacherId || loading || saving" @click="load">重新加载</el-button>
    </div>

    <el-empty v-if="!teacherId" description="请先选择要考核的教师" />
    <el-alert v-else-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
    <div v-else v-loading="loading" class="assessment-body">
      <el-form v-if="recommendation" :disabled="saving" label-position="top">
        <div v-if="references" class="assessment-references">
          <div>
            <strong>当月教案任务</strong>
            <p v-if="references.lesson_plan_expected">已提交 {{ references.lesson_plan_submitted }} / 应交 {{ references.lesson_plan_expected }} 项</p>
            <p v-else>当月无已发布的教案任务记录</p>
            <small v-if="references.lesson_plan_due_expected">已截止任务中，已提交 {{ references.lesson_plan_due_submitted }} / 应交 {{ references.lesson_plan_due_expected }} 项。</small>
            <small v-else-if="references.lesson_plan_expected">教案任务尚未截止，暂不按提交量建议分数。</small>
            <small>提交量供备课参考，规定教案数量、书写质量由教务核实。</small>
          </div>
          <div>
            <strong>当月听评课</strong>
            <p v-if="references.classroom_evaluation_count">已审核 {{ references.classroom_evaluation_count }} 条，原始均分 {{ references.classroom_evaluation_average?.toFixed(2) }}</p>
            <p v-else>当月无已审核的听评课记录</p>
            <small>上课按课堂行为规范核分，教学反馈使用学生掌握情况测评。</small>
          </div>
        </div>

        <el-collapse class="assessment-evidence">
          <el-collapse-item name="evidence" title="填写考核依据，按制度生成建议分（选填）">
            <div class="evidence-grid">
              <fieldset>
                <legend>师德与德育</legend>
                <el-checkbox :model-value="Boolean(evidence.ethics)" @change="openEvidence('ethics', Boolean($event))">已核对师德师风</el-checkbox>
                <template v-if="evidence.ethics">
                  <el-form-item label="体罚、师德违规或歧视等次数">
                    <el-input-number v-model="evidence.ethics.violations" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-form-item label="拒不服从安排或未按时完成临时工作次数">
                    <el-input-number v-model="evidence.ethics.unfinished_assignments" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-checkbox v-model="evidence.ethics.has_illegal_conduct">核实存在违法犯罪行为</el-checkbox>
                </template>
                <el-form-item label="首问责任未按要求落实次数">
                  <el-input-number v-model="evidence.moral_education_violations" :min="0" :max="10000" :precision="0" placeholder="未核对" />
                </el-form-item>
              </fieldset>
              <fieldset>
                <legend>教学计划与总结</legend>
                <el-checkbox :model-value="Boolean(evidence.planning)" @change="openEvidence('planning', Boolean($event))">已核对教学计划和总结</el-checkbox>
                <template v-if="evidence.planning">
                  <el-form-item label="迟交（未超过一周）或质量不合格次数">
                    <el-input-number v-model="evidence.planning.late_or_unqualified" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-form-item label="超过一周未交的项目数">
                    <el-input-number v-model="evidence.planning.missing_over_one_week" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                </template>
              </fieldset>
              <fieldset>
                <legend>备课</legend>
                <el-checkbox :model-value="Boolean(evidence.preparation)" @change="openEvidence('preparation', Boolean($event))">使用教务核对的备课依据</el-checkbox>
                <template v-if="evidence.preparation">
                  <p class="rubric-note">专业课按周总课时的 40% 核算书写课时量，2 课时 1 案。文化课单年级单科目 1 课时 1 案，跨年级或跨科目 2 课时 1 案。</p>
                  <p class="rubric-note">不足 40% 建议 2 分，40% 至不足 60% 建议 3 分，60% 以上未满足 A 等条件时建议 4 分，由教务核定。</p>
                  <p class="rubric-note">A 等要求按时足额、格式规范、环节齐全、重难点突出，教学过程、活动、作业和教学后记详实，无缺项和扣分。</p>
                  <el-form-item label="本月规定教案数量">
                    <el-input-number v-model="evidence.preparation.required_count" :min="1" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-form-item label="核实完成的教案数量">
                    <el-input-number v-model="evidence.preparation.completed_count" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-form-item label="未按授课进度备齐次数">
                    <el-input-number v-model="evidence.preparation.progress_violations" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <div class="evidence-checks">
                    <el-checkbox v-model="evidence.preparation.missing_in_class">无教案或实训方案上课</el-checkbox>
                    <el-checkbox v-model="evidence.preparation.ghostwritten">查实他人或机器代写</el-checkbox>
                    <el-checkbox v-model="evidence.preparation.poor_quality">内容过简或书写潦草</el-checkbox>
                    <el-checkbox v-model="evidence.preparation.meets_a_requirements">按时足额、质量符合 A 等且无扣分</el-checkbox>
                  </div>
                </template>
              </fieldset>
              <fieldset>
                <legend>作业批改与教学反馈</legend>
                <el-form-item label="作业批改等次">
                  <el-select v-model="evidence.assignment_grade" clearable :value-on-clear="null" placeholder="未核对">
                    <el-option label="A（5 分）· 批改反馈和评选台账完整" value="A" />
                    <el-option label="B（4 分）· 批改规范，评选资料基本齐全" value="B" />
                    <el-option label="C（3 分）· 反馈简单，评选落实或资料不足" value="C" />
                    <el-option label="D（2 分）· 批改滞后，评选和资料明显不足" value="D" />
                  </el-select>
                </el-form-item>
                <el-form-item label="学生掌握情况测评得分率（%）">
                  <el-input-number v-model="evidence.feedback_percentage" :min="0" :max="100" :precision="2" placeholder="未测评" />
                </el-form-item>
              </fieldset>
              <fieldset>
                <legend>教研活动</legend>
                <p class="rubric-note">无故缺席和迟到在出勤项按制度核定。</p>
                <el-checkbox :model-value="Boolean(evidence.research)" @change="openEvidence('research', Boolean($event))">已核对教研活动</el-checkbox>
                <template v-if="evidence.research">
                  <el-form-item label="先进经验推广次数">
                    <el-input-number v-model="evidence.research.sharing_count" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-form-item label="先进经验推广合计加分（每次 1～2 分）">
                    <el-input-number v-model="evidence.research.sharing_points" :min="0" :precision="2" />
                  </el-form-item>
                  <el-form-item label="示范课或探讨课节数">
                    <el-input-number v-model="evidence.research.demonstration_count" :min="0" :max="10000" :precision="0" />
                  </el-form-item>
                  <el-form-item label="示范课或探讨课合计加分（每节 0.5～1 分）">
                    <el-input-number v-model="evidence.research.demonstration_points" :min="0" :precision="2" />
                  </el-form-item>
                </template>
              </fieldset>
            </div>
            <el-button :loading="recommending" @click="preview">计算建议分</el-button>
          </el-collapse-item>
        </el-collapse>

        <p v-if="evidenceChanged" class="rubric-note">考核依据已修改，可重新计算建议分。最终得分仍由教务填写。</p>
        <p v-else-if="savedBasis" class="rubric-note">建议分显示上次保存时的计算结果。上方业务数据为当前统计，可重新计算。</p>
        <div v-for="group in groups" :key="group.title" class="score-group">
          <h3>{{ group.title }}</h3>
          <div v-for="item in group.items" :key="item.key" class="score-row">
            <div>{{ item.label }} <small>满分 {{ item.max }}</small></div>
            <div v-if="!evidenceChanged && recommendation.suggestions[item.key]" class="score-suggestion">
              <strong>建议 {{ recommendation.suggestions[item.key]?.score }} 分</strong>
              <small>{{ recommendation.suggestions[item.key]?.source }}</small>
            </div>
            <small v-else>
              {{ item.key === 'attendance_score' ? '按学校考勤制度核定' : item.key === 'classroom_score' ? '按课堂行为规范核定' : '暂无建议' }}
            </small>
            <el-input-number v-model="scores[item.key]" :min="0" :max="item.max" :precision="2" :step="0.5"
              :aria-label="`${item.label}最终得分`" placeholder="最终得分" controls-position="right" />
          </div>
        </div>
        <el-form-item label="核分说明">
          <el-input v-model="note" type="textarea" :rows="2" maxlength="1000" show-word-limit
            placeholder="可记录扣分、加分依据及与建议分不同的原因" />
        </el-form-item>
        <small v-if="record">上次保存于 {{ dayjs(record.updated_at).format("YYYY-MM-DD HH:mm") }}</small>
      </el-form>
      <el-alert v-if="actionError" :title="actionError" type="error" :closable="false" show-icon />
    </div>
    </div>
    <template #footer>
      <div class="assessment-footer">
        <div v-if="teacherId">最终总分 <strong>{{ total }}</strong> / 55 <small v-if="!finalScores">请填写全部 9 项</small></div>
        <div>
          <el-button :disabled="saving" @click="visible = false">关闭</el-button>
          <el-button type="primary" :loading="saving" :disabled="!teacherId || loading || recommending || Boolean(loadError) || !finalScores" @click="save">
            保存最终分数
          </el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.assessment-content { max-height: 64vh; overflow-y: auto; padding-right: 8px; }
.assessment-intro { margin: 0 0 14px; color: var(--el-text-color-secondary); }
.assessment-toolbar, .assessment-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.assessment-toolbar { justify-content: flex-start; margin-bottom: 16px; }
.assessment-toolbar .el-select { width: 190px; }
.assessment-body { min-height: 120px; }
.assessment-references, .evidence-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(310px, 100%), 1fr));
  gap: 12px;
}
.assessment-references > div, fieldset {
  min-width: 0;
  margin: 0;
  padding: 12px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}
.assessment-references p { margin: 6px 0; }
.assessment-references small { display: block; }
.assessment-evidence { margin: 16px 0; }
.evidence-grid { margin-bottom: 12px; }
.evidence-checks { display: flex; flex-direction: column; }
.evidence-checks :deep(.el-checkbox) { white-space: normal; height: auto; min-height: 32px; }
.rubric-note { color: var(--el-text-color-secondary); }
.score-group { margin-bottom: 12px; }
.score-group h3 { background: var(--el-fill-color-light); padding: 7px 10px; font-size: 14px; }
.score-row {
  display: grid;
  grid-template-columns: minmax(110px, 1fr) minmax(120px, 2fr) auto;
  align-items: center;
  gap: 12px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.score-row small, .assessment-references small { color: var(--el-text-color-secondary); }
.score-suggestion small { display: block; }
.assessment-footer strong { color: var(--el-color-primary); font-size: 20px; }
@media (max-width: 560px) {
  .score-row { grid-template-columns: 1fr auto; }
  .score-row > :nth-child(2) { grid-row: 2; grid-column: 1 / -1; }
}
</style>
