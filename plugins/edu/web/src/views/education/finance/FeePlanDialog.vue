<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import dayjs from "dayjs";
import {
  feeOptions,
  createFeePlan,
  issueFeePeriod,
} from "@plugins/edu/web/src/api/educationFeeManagement";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
const emit = defineEmits<{ done: [] }>();
const visible = ref(false),
  issuing = ref(false),
  busy = ref(false);
const options = ref<any>({
  orgs: [],
  classes: [],
  students: [],
  standards: [],
});
const preview = ref<any>();
const narrowAudience = ref(false), useFutureGrade = ref(false);
const form = reactive<any>({});
let optionVersion = 0;
async function loadOptions(keyword = "") {
  const version = ++optionVersion;
  try {
    const { data } = await feeOptions({
      purpose: "plan",
      org_id: form.org_id || undefined,
      keyword,
    });
    if (version !== optionVersion) return;
    options.value = data;
    if (!form.org_id && data.orgs?.length === 1) {
      form.org_id = data.orgs[0].value; await loadOptions(keyword); return;
    }
    if (!issuing.value && !form.academic_year_id) {
      const today = dayjs().format("YYYY-MM-DD");
      const current = (data.academic_years || []).find((y: any) => y.start_date <= today && y.end_date >= today);
      if (current) { form.academic_year_id = current.value; academicYearChanged(); }
    }
  } catch (e) {
    message(getHttpErrorMessage(e, "选项加载失败"), { type: "error" });
  }
}
async function open(plan?: any) {
  issuing.value = !!plan;
  narrowAudience.value = false; useFutureGrade.value = false;
  preview.value = undefined;
  Object.keys(form).forEach((k) => delete form[k]);
  Object.assign(
    form,
    plan
      ? {
          plan_id: plan.id,
          plan_name: plan.plan_name,
          org_id: plan.org_id,
          class_ids: [],
          on_date: dayjs().format("YYYY-MM-DD") < plan.valid_from || dayjs().format("YYYY-MM-DD") >= plan.valid_to ? plan.valid_from : dayjs().format("YYYY-MM-DD"),
          bill_date: dayjs().format("YYYY-MM-DD"),
          due_date: dayjs().add(30, "day").format("YYYY-MM-DD"),
          student_ids: [],
        }
      : {
          org_id: "",
          plan_name: "",
          valid_from: dayjs().format("YYYY-MM-DD"),
          valid_to: "", period_end: "", period_kind: "academic_year", academic_year_id: "",
          standard_ids: [],
          class_ids: [],
          student_ids: [],
          grade_level: undefined,
          pricing_grade_level: undefined,
          cohort: undefined,
        },
  );
  form.waiver_rules = [];
  visible.value = true;
  await loadOptions();
}
watch(
  form,
  () => {
    preview.value = undefined;
  },
  { deep: true },
);
async function orgChanged() {
  form.standard_ids = [];
  form.student_ids = [];
  form.class_ids = [];
  form.waiver_rules = [];
  form.academic_year_id = "";
  form.grade_level = undefined; form.cohort = undefined; form.pricing_grade_level = undefined;
  narrowAudience.value = false; useFutureGrade.value = false;
  await loadOptions();
}
async function execute(dryRun: boolean) {
  let payload = { ...form, is_preview: dryRun };
  if (issuing.value) {
    if (!form.on_date || !form.bill_date || !form.due_date) { message("请选择要收取的期间、出账日期和缴费截止日", { type: "warning" }); return; }
    payload = { ...payload, class_ids: narrowAudience.value ? form.class_ids : [], student_ids: narrowAudience.value ? form.student_ids : [] };
  }
  if (!issuing.value) {
    if (!form.org_id || !form.standard_ids?.length || !form.plan_name?.trim() || !form.valid_from || !form.period_end) {
      message("请填写计划名称、学校、收费期间并选择收费标准", { type: "warning" }); return;
    }
    if (form.period_kind === "academic_year" && !form.academic_year_id) {
      message("请选择已维护的学年，或改用自定义期间", { type: "warning" }); return;
    }
    if (form.period_end < form.valid_from) { message("期间结束日须不早于开始日", { type: "warning" }); return; }
    if (useFutureGrade.value && !form.pricing_grade_level) { message("请填写本次计划采用的计价年级", { type: "warning" }); return; }
    payload = { ...payload, valid_to: dayjs(form.period_end).add(1, "day").format("YYYY-MM-DD"),
      is_scope_derived: true, pricing_grade_level: useFutureGrade.value ? form.pricing_grade_level : null,
      class_ids: narrowAudience.value ? form.class_ids : [], student_ids: narrowAudience.value ? form.student_ids : [],
      grade_level: narrowAudience.value ? form.grade_level || null : null, cohort: narrowAudience.value ? form.cohort || null : null };
  }
  busy.value = true;
  try {
    const { data } = await (issuing.value ? issueFeePeriod : createFeePlan)(payload);
    if (dryRun) preview.value = data;
    else {
      message(issuing.value ? "出账完成" : "收费计划已发布", {
        type: "success",
      });
      visible.value = false;
      emit("done");
    }
  } catch (e) {
    preview.value = undefined;
    message(getHttpErrorMessage(e, "操作失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function academicYearChanged() {
  const year = (options.value.academic_years || []).find((y: any) => y.value === form.academic_year_id);
  if (!year) return;
  form.valid_from = year.start_date; form.period_end = year.end_date;
  const isSuggestedName = (options.value.academic_years || []).some((y: any) => form.plan_name === `${y.label} 学年收费计划`);
  if (!form.plan_name || isSuggestedName) form.plan_name = `${year.label} 学年收费计划`;
}
watch([narrowAudience, useFutureGrade], () => { preview.value = undefined; });
defineExpose({ open });
</script>
<template>
  <el-dialog
    v-model="visible"
    :title="issuing ? '按期间手动出账' : '建立收费计划'"
    width="1000px"
    :show-close="!busy"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    append-to-body
  >
    <el-steps :active="preview ? 2 : 0" simple class="plan-steps"><el-step :title="issuing ? '选择收费期间' : '选择学年与标准'" /><el-step title="预览学生与金额" /><el-step :title="issuing ? '确认生成账单' : '确认保存计划'" /></el-steps>
    <el-form label-width="140px" :disabled="busy">
      <template v-if="!issuing">
        <el-alert type="info" :closable="false" class="mb-4" title="先选学年，再选要收的学费、住宿费等标准，最后预览并保存。保存计划只安排费用，不生成账单；保存后点击“生成缴费账单”才正式出账。" />
        <el-form-item label="学校／校区" required><el-select v-model="form.org_id" @change="orgChanged"><el-option v-for="o in options.orgs" :key="o.value" v-bind="o" /></el-select></el-form-item>
        <el-form-item label="计划名称" required><el-input v-model="form.plan_name" maxlength="128" placeholder="例如：2026—2027 学年收费计划" /></el-form-item>
        <el-divider content-position="left">1. 选择本次收费覆盖的期间</el-divider>
        <el-form-item label="期间方式"><el-radio-group v-model="form.period_kind" @change="form.period_kind === 'academic_year' && academicYearChanged()"><el-radio value="academic_year">按学年</el-radio><el-radio value="custom">自定义期间</el-radio></el-radio-group></el-form-item>
        <el-form-item v-if="form.period_kind === 'academic_year'" label="执行学年" required>
          <el-select v-model="form.academic_year_id" placeholder="选择本校已维护的学年" @change="academicYearChanged"><el-option v-for="o in options.academic_years || []" :key="o.value" v-bind="o" /></el-select>
          <p class="hint">自动带入学年起止日；没有可选学年时，可先维护学年或使用自定义期间。</p>
        </el-form-item>
        <el-form-item label="期间开始日" required><el-date-picker v-model="form.valid_from" value-format="YYYY-MM-DD" :disabled="form.period_kind === 'academic_year'" /></el-form-item>
        <el-form-item label="期间结束日" required><el-date-picker v-model="form.period_end" value-format="YYYY-MM-DD" :disabled="form.period_kind === 'academic_year'" />
          <p class="hint">包含结束当天。年度计划填该学年的最后一天；例如本校学年为 2026-09-01 至 2027-08-31，就按此期间执行。只有确需覆盖整个学程时，才填毕业收费截止日。</p>
        </el-form-item>
        <el-divider content-position="left">2. 选择本期间执行的收费标准</el-divider>
        <el-form-item label="收费标准" required><el-select v-model="form.standard_ids" multiple filterable class="w-full" placeholder="选择学费、住宿费、餐费等已有标准"><el-option v-for="o in options.standards" :key="o.value" v-bind="o" /><template #empty><el-empty description="没有可用标准，请先在收费标准中新增，并核对学校和有效日期。" :image-size="48" /></template></el-select>
          <p class="hint">标准已限定年级、入学年份、专业、班级或待遇名单；系统按标准匹配学生，小范围规则优先。未匹配的学生不纳入本次计划。</p>
        </el-form-item>
        <el-collapse class="mb-4"><el-collapse-item :title="`特殊情况才设置：分批安排／未来年级价格${narrowAudience || useFutureGrade ? '（已启用）' : '（未启用）'}`" name="advanced">
          <el-form-item label="分批发布"><el-checkbox v-model="narrowAudience">在标准范围内进一步缩小本次发布对象</el-checkbox></el-form-item>
          <template v-if="narrowAudience">
            <p class="hint">只用于分校区、班级或个别学生分批发布。最终学生仍须匹配所选标准，留空表示不额外限制。</p>
            <el-form-item label="仅发布这些班级"><el-select v-model="form.class_ids" multiple filterable class="w-full"><el-option v-for="o in options.classes" :key="o.value" v-bind="o" /></el-select></el-form-item>
            <el-form-item label="仅发布当前年级"><el-input-number v-model="form.grade_level" :min="1" :max="20" /></el-form-item>
            <el-form-item label="仅发布入学年份"><el-input-number v-model="form.cohort" :min="1900" :max="2200" /></el-form-item>
            <el-form-item label="仅发布这些学生"><el-select v-model="form.student_ids" multiple remote filterable :remote-method="loadOptions" class="w-full"><el-option v-for="o in options.students" :key="o.value" v-bind="o" /></el-select></el-form-item>
          </template>
          <el-form-item label="提前安排未来年级"><el-checkbox v-model="useFutureGrade">本计划采用指定年级的标准计价</el-checkbox></el-form-item>
          <el-form-item v-if="useFutureGrade" label="本计划计价年级"><el-input-number v-model="form.pricing_grade_level" :min="1" :max="20" />
            <p class="hint">一般年度计划无需勾选，按学生当前班级年级匹配。仅提前安排升入二、三年级的费用时使用，并为对应未来学年分别建立计划；学生当前资料保留。</p>
          </el-form-item>
        </el-collapse-item></el-collapse>
        <el-collapse class="mb-4"><el-collapse-item :title="`有减免才设置：减免学费等费用${form.waiver_rules.length ? '（已设置 ' + form.waiver_rules.length + ' 条）' : '（未设置）'}`" name="waivers">
        <p class="hint">先按各专业标准确定原价，再按学生档案或特殊待遇名单核定每期减免。走读生住宿费自动设为不适用；勤工俭学身份取自学生档案，缓缴金额和期限另行核定。同一项目不叠加多条规则。</p>
        <template v-for="(rule, index) in form.waiver_rules" :key="index">
          <el-divider content-position="left">减免规则 {{ Number(index) + 1 }}</el-divider>
          <el-form-item label="收费项目" required><el-select v-model="rule.fee_item_id" filterable class="w-full"><el-option v-for="o in options.fee_items || []" :key="o.value" v-bind="o" /></el-select></el-form-item>
          <el-form-item label="减免对象" required><el-select v-model="rule.audience_key" @change="rule.treatment_group_id = null"><el-option label="学生档案：勤工俭学" value="work_study" /><el-option label="学生档案：走读" value="day" /><el-option label="学生档案：寄宿" value="boarding" /><el-option label="特殊待遇名单" value="treatment" /></el-select></el-form-item>
          <el-form-item v-if="rule.audience_key === 'treatment'" label="特殊待遇名单" required><el-select v-model="rule.treatment_group_id" filterable class="w-full"><el-option v-for="o in options.treatment_groups || []" :key="o.value" v-bind="o" /></el-select></el-form-item>
          <el-form-item label="减免方式" required><el-select v-model="rule.method_key" @change="rule.value = 0"><el-option label="固定金额减免" value="amount" /><el-option label="按原价比例减免" value="percent" /><el-option label="全免" value="full" /></el-select></el-form-item>
          <el-form-item v-if="rule.method_key !== 'full'" :label="rule.method_key === 'percent' ? '减免比例（%）' : '每期减免金额（元）'" required><el-input-number v-model="rule.value" :min="0" :max="rule.method_key === 'percent' ? 100 : undefined" :precision="2" /><span v-if="rule.method_key === 'percent'" class="hint">填写20表示减免原价的20%，仍应缴80%。</span></el-form-item>
          <el-form-item label="减免原因" required><el-input v-model="rule.reason" maxlength="500" /><el-button text type="danger" @click="form.waiver_rules.splice(index, 1)">移除此规则</el-button></el-form-item>
        </template>
        <el-form-item><el-button v-if="hasPerms('ar_adjustment:manage')" :disabled="form.waiver_rules.length >= 100" @click="form.waiver_rules.push({ fee_item_id: '', audience_key: 'work_study', treatment_group_id: null, method_key: 'amount', value: 0, reason: '' })">添加减免规则</el-button><span v-else class="hint">核定减免需要账单调整权限。</span></el-form-item>
        </el-collapse-item></el-collapse>
        <p class="hint">没有特殊情况，以上两项均不用展开。点击下方“预览学生与金额”，核对后再保存计划。</p>
      </template>
      <template v-else>
        <el-alert type="info" :closable="false" class="mb-4" title="本次为计划内学生生成正式缴费账单。选择要收取的月份或学年，再预览学生和金额；已经出过账的相同期间会自动跳过。" />
        <el-form-item label="收费计划">{{ form.plan_name }}</el-form-item>
        <el-collapse class="mb-4"><el-collapse-item title="只给部分学生出账时设置（默认处理本计划全部学生）" name="audience">
        <el-form-item label="出账对象"><el-checkbox v-model="narrowAudience">本次只处理指定班级或学生</el-checkbox></el-form-item>
        <template v-if="narrowAudience">
        <el-form-item label="仅这些班级"
          ><el-select
            v-model="form.class_ids"
            multiple
            filterable
            style="width: 100%"
            ><el-option
              v-for="o in options.classes"
              :key="o.value"
              v-bind="o" /></el-select
        ></el-form-item>
        <el-form-item label="仅这些学生"
          ><el-select
            v-model="form.student_ids"
            multiple
            remote
            filterable
            :remote-method="loadOptions"
            style="width: 100%"
            ><el-option
              v-for="o in options.students"
              :key="o.value"
              v-bind="o" /></el-select
          ><span class="hint"
            >仅选择计划内学生；留空处理计划内符合班级范围的全部学生</span
          ></el-form-item
        >
        </template></el-collapse-item></el-collapse>
        <el-form-item label="要收取哪个期间" required
          ><el-date-picker
            v-model="form.on_date"
            value-format="YYYY-MM-DD"
          /><span class="hint"
            >月费选要收费的月份内任一天，学年费选该学年内任一天。系统按各标准的周期生成账单，同一计划可能同时包含月费和学年费；请在预览中核对。</span
          ></el-form-item
        >
        <el-form-item label="账单日期" required
          ><el-date-picker v-model="form.bill_date" value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item label="缴费截止日" required
          ><el-date-picker v-model="form.due_date" value-format="YYYY-MM-DD"
        /></el-form-item>
      </template>
    </el-form>
    <el-alert
      title="月费按学期日期排除整月寒暑假；当月只要与学期有重叠，按固定月额收取，暂不按天数或请假折算。"
      type="info"
      :closable="false"
    />
    <template v-if="preview">
      <p v-if="issuing">本次待出账 {{ preview.count }} 条收费明细，净应收合计 {{ Number(preview.total_amount || 0).toFixed(2) }} 元；已出账跳过 {{ preview.skipped_count || 0 }} 条。</p>
      <p v-else>将为 {{ preview.matched_student_count ?? 0 }} 名学生保存 {{ preview.arrangement_count }} 条收费安排。本次不会生成账单或登记收款。</p>
      <p v-if="!issuing" class="hint">匹配 {{ preview.matched_student_count ?? 0 }} 名学生；{{ preview.excluded_student_count ?? 0 }} 名学生未匹配所选标准，未纳入本次计划。下表金额为每期金额，按标准周期执行。</p>
      <el-alert v-if="!(preview.count ?? preview.arrangement_count)" type="warning" :closable="false" :title="issuing ? '没有可生成的账单：请核对所选期间、学生范围及学期日期；月费会排除整月假期，已出账的期间也会跳过。' : '没有匹配学生：请检查收费标准的适用范围、有效日期及学生班级和学籍资料。'" />
      <el-alert v-if="preview.unmatched?.length" type="warning" :closable="false" title="部分收费项目缺少可用标准，请先补齐下方列出的标准，再重新预览。" />
      <el-table :data="preview.items" max-height="300"
        ><el-table-column prop="student_no" label="学号" /><el-table-column
          prop="student_name"
          label="学生" /><el-table-column
          prop="item_name"
          label="项目" /><el-table-column
          prop="standard_name"
          label="采用标准"
          v-if="!issuing" /><el-table-column
          prop="period_label"
          label="期间"
          v-if="issuing" /><el-table-column
          prop="amount"
          :label="issuing ? '本期净应收' : '每期标准金额'" /><el-table-column
          prop="waiver_amount"
          label="减免"
      /><el-table-column v-if="!issuing" prop="payable_amount" label="每期应缴" /><el-table-column v-if="!issuing" prop="waiver_reason" label="减免依据" min-width="200" /></el-table>
      <el-table
        v-if="preview.unmatched?.length"
        :data="preview.unmatched"
        max-height="180"
        ><el-table-column
          prop="student_no"
          label="未匹配学号" /><el-table-column
          prop="item_name"
          label="待补标准的项目"
      /></el-table>
    </template>
    <template #footer
      ><el-button :disabled="busy" @click="visible = false">取消</el-button
      ><el-button :loading="busy" @click="execute(true)">{{ preview ? "重新预览学生与金额" : "预览学生与金额" }}</el-button
      ><el-button
        type="primary"
        :loading="busy"
        :disabled="
          !preview ||
          !!preview.unmatched?.length ||
          !(preview.count ?? preview.arrangement_count)
        "
        @click="execute(false)"
        >{{ issuing ? "确认生成账单" : "确认保存计划（不出账）" }}</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped>
.plan-steps { margin-bottom: 20px; }
.hint {
  width: 100%;
  margin: 6px 0 0;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
