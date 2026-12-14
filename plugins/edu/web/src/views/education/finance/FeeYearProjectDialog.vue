<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import {
  saveYearProject,
  downloadYearPriceTemplate,
} from "@plugins/edu/web/src/api/educationFeeYear";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import {
  templateScopes,
  parsePriceRows,
  checkPriceDuplicates,
} from "./feeYearPriceImport";
const importInput = ref<HTMLInputElement>();
const importVisible = ref(false),
  importBusy = ref(false),
  importMode = ref("append");
const importedPrices = ref<any[]>([]);
const expandedPriceSections = ref<string[]>(["prices"]);
let importRequest = 0;
const templateScope = ref("grade");
const templateVisible = ref(false);
const templateBusy = ref(false);
async function downloadPriceTemplate() {
  templateBusy.value = true;
  try {
    const blob = await downloadYearPriceTemplate(
      props.scheme.id,
      templateScope.value,
    );
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `收费价格模板-${templateScopes.find((v) => v.value === templateScope.value)?.label}.xlsx`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    templateVisible.value = false;
  } catch (e) {
    message(getHttpErrorMessage(e, "模板下载失败"), { type: "warning" });
  } finally {
    templateBusy.value = false;
  }
}

async function readPriceFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  importedPrices.value = [];
  if (
    !file.name.toLowerCase().endsWith(".xlsx") ||
    file.size > 5 * 1024 * 1024
  ) {
    message("请选择5MB以内的xlsx文件", { type: "warning" });
    return;
  }
  const request = ++importRequest;
  importBusy.value = true;
  try {
    const XLSX = await import("xlsx");
    const workbook = XLSX.read(await file.arrayBuffer(), { type: "array" });
    const rows = XLSX.utils.sheet_to_json<unknown[]>(
      workbook.Sheets[workbook.SheetNames[0]],
      { header: 1, raw: true, defval: "" },
    );
    if (request !== importRequest || !visible.value) return;
    importedPrices.value = parsePriceRows(
      rows,
      props.options,
      form.collection_method_key,
    );
    importMode.value =
      form.prices.length === 1 && form.prices[0].amount == null
        ? "replace"
        : "append";
    importVisible.value = true;
  } catch (e) {
    message(e instanceof Error ? e.message : "无法读取价格文件", {
      type: "error",
    });
  } finally {
    importBusy.value = false;
  }
}
function applyPriceImport() {
  try {
    const rows =
      importMode.value === "replace"
        ? importedPrices.value
        : [...form.prices, ...importedPrices.value];
    checkPriceDuplicates(rows);
    form.prices = rows.map((r: any) => ({ ...r }));
    expandedPriceSections.value = [];
    importVisible.value = false;
    message("价格已填入，请核对后保存项目", { type: "success" });
  } catch (e) {
    message((e as Error).message, { type: "warning" });
  }
}
const props = defineProps<{ scheme: any; options: any }>();
const emit = defineEmits<{
  saved: [id: string, supplement: boolean];
  searchStudents: [keyword: string];
}>();
const visible = ref(false),
  busy = ref(false);
const form = reactive<any>({});
const previousType = ref("");
const types = [
  { value: "tuition", label: "学费" },
  { value: "accommodation", label: "住宿费" },
  { value: "textbook", label: "教材费" },
  { value: "agency", label: "代收费" },
  { value: "meal", label: "餐费" },
  { value: "living", label: "生活费" },
  { value: "deposit", label: "押金" },
  { value: "other", label: "其他" },
];
const scopes = [
  { value: "all", label: "默认金额（所有收费对象）" },
  { value: "grade", label: "按计价年级" },
  { value: "major", label: "按专业" },
  { value: "grade_major", label: "按计价年级与专业" },
  { value: "class", label: "按班级" },
  { value: "treatment", label: "按特殊待遇名单" },
  { value: "student", label: "按指定学生" },
];
const priceLabel = computed(() =>
  ["academic_year", "split"].includes(form.collection_method_key)
    ? "全年金额（元）"
    : form.collection_method_key === "month"
      ? "第一学期每月（元）"
      : form.collection_method_key === "term"
        ? "第一学期金额（元）"
        : "本次金额（元）",
);
function price() {
  return {
    scope_type_key: "all",
    amount: undefined,
    second_amount: null,
    first_installment: null,
  };
}
function open(row?: any, supplement = false) {
  importRequest++;
  importBusy.value = false;
  importVisible.value = false;
  templateVisible.value = false;
  importedPrices.value = [];
  Object.keys(form).forEach((k) => delete form[k]);
  Object.assign(
    form,
    row
      ? JSON.parse(JSON.stringify(row))
      : {
          project_name: "",
          item_type_code: supplement ? "other" : "tuition",
          collection_method_key: supplement ? "once" : "academic_year",
          collect_term_no: 1,
          audience_key: "all",
          class_id: null,
          treatment_group_id: null,
          student_id: null,
          is_supplement: supplement,
          is_refundable: true,
          is_active: true,
          prices: [price()],
          concessions: [],
        },
  );
  form.grade_levels ||= [];
  form.class_ids ||= form.class_id ? [form.class_id] : [];
  form.student_ids ||= form.student_id ? [form.student_id] : [];
  form.class_id = null;
  form.student_id = null;
  for (const row of form.prices)
    for (const key of ["amount", "second_amount", "first_installment"])
      if (row[key] != null) row[key] = Number(row[key]);
  for (const row of form.concessions) row.value = Number(row.value);
  if (!row && !supplement) form.project_name = "学费";
  expandedPriceSections.value = form.prices.length > 10 ? [] : ["prices"];
  previousType.value = form.item_type_code;
  changeMethod();
  visible.value = true;
}
function changeType() {
  if (types.some((t) => t.label === form.project_name))
    form.project_name =
      types.find((t) => t.value === form.item_type_code)?.label || "";
  if (form.item_type_code === "accommodation") {
    form.audience_key = "boarding";
    changeAudience();
  } else if (
    previousType.value === "accommodation" &&
    form.audience_key === "boarding"
  ) {
    form.audience_key = "all";
    changeAudience();
  }
  previousType.value = form.item_type_code;
}
function changeMethod() {
  for (const row of form.prices) {
    if (form.collection_method_key !== "split") row.first_installment = null;
    if (!["term", "month"].includes(form.collection_method_key))
      row.second_amount = null;
  }
}
function changeAudience() {
  form.grade_levels = [];
  form.class_ids = [];
  form.student_ids = [];
  form.class_id = null;
  form.treatment_group_id = null;
  form.student_id = null;
}
function changeScope(row: any) {
  for (const key of [
    "grade_level",
    "major_id",
    "class_id",
    "treatment_group_id",
    "student_id",
    "cohort",
  ])
    row[key] = null;
}
async function save() {
  if (!form.project_name.trim()) {
    message("请填写收费项目名称", { type: "warning" });
    return;
  }
  if (form.prices.some((p: any) => p.amount == null)) {
    message("请填写每条价格的金额；0表示明确不收费", { type: "warning" });
    return;
  }
  busy.value = true;
  try {
    const result = await saveYearProject(props.scheme.id, form.id, {
      ...form,
      expected_revision: props.scheme.revision,
    });
    visible.value = false;
    emit("saved", result.data.id, form.is_supplement);
  } catch (e) {
    message(getHttpErrorMessage(e, "保存失败，请核对填写内容"), {
      type: "error",
    });
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>
<template>
  <el-dialog
    v-model="visible"
    :title="
      form.is_supplement
        ? '补充本学期收费'
        : form.id
          ? '编辑收费项目'
          : '新增常规收费'
    "
    width="min(1050px, 96vw)"
    :show-close="!busy"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    append-to-body
  >
    <div class="form-context">
      <el-tag>{{ scheme.scheme_name }}</el-tag
      ><el-tag type="info">{{
        form.is_supplement ? "临时补充收费" : "常规收费"
      }}</el-tag>
    </div>
    <el-form label-width="155px" :disabled="busy || importBusy">
      <el-form-item label="项目名称" required
        ><el-input
          v-model="form.project_name"
          maxlength="128"
          placeholder="例如：学费、餐费、职业技能考试费"
      /></el-form-item>
      <el-form-item label="项目分类" required
        ><el-select v-model="form.item_type_code" @change="changeType"
          ><el-option v-for="o in types" :key="o.value" v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item v-if="!form.is_supplement" label="怎么收取" required
        ><el-select v-model="form.collection_method_key" @change="changeMethod"
          ><el-option label="每学年收一次" value="academic_year" /><el-option
            label="每学期收一次"
            value="term" /><el-option
            label="按月收取"
            value="month" /><el-option
            label="全年总额分两个学期收取"
            value="split" /></el-select
      ></el-form-item>
      <el-form-item
        v-if="['academic_year', 'once'].includes(form.collection_method_key)"
        :label="form.is_supplement ? '所属学期' : '安排收取学期'"
        required
        ><el-radio-group v-model="form.collect_term_no"
          ><el-radio :value="1">第一学期</el-radio
          ><el-radio :value="2">第二学期</el-radio></el-radio-group
        ><span v-if="!form.is_supplement" class="hint"
          >费用仍归属全年，本学年只收一次。</span
        ></el-form-item
      >
      <el-form-item label="哪些学生要交" required
        ><el-select v-model="form.audience_key" @change="changeAudience"
          ><el-option label="本学年全部在读学生" value="all" /><el-option
            label="指定年级"
            value="grade" /><el-option
            label="寄宿学生"
            value="boarding" /><el-option
            label="指定班级"
            value="class" /><el-option
            label="特殊待遇名单"
            value="treatment" /><el-option
            label="指定学生"
            value="student" /></el-select
      ></el-form-item>
      <el-form-item
        v-if="form.audience_key === 'grade'"
        label="指定年级"
        required
        ><el-select v-model="form.grade_levels" multiple
          ><el-option
            v-for="grade in [1, 2, 3]"
            :key="grade"
            :value="grade"
            :label="`${grade}年级`" /></el-select
      ></el-form-item>
      <el-form-item
        v-if="form.audience_key === 'class'"
        label="指定班级"
        required
        ><el-select
          v-model="form.class_ids"
          multiple
          collapse-tags
          collapse-tags-tooltip
          filterable
          ><el-option
            v-for="o in options.classes"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item
        v-if="form.audience_key === 'treatment'"
        label="指定待遇名单"
        required
        ><el-select v-model="form.treatment_group_id" filterable
          ><el-option
            v-for="o in options.treatment_groups"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item
        v-if="form.audience_key === 'student'"
        label="指定学生"
        required
        ><el-select
          v-model="form.student_ids"
          multiple
          collapse-tags
          collapse-tags-tooltip
          reserve-keyword
          filterable
          remote
          :remote-method="(keyword: string) => emit('searchStudents', keyword)"
          ><el-option
            v-for="o in options.students"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <el-collapse v-model="expandedPriceSections" class="price-settings"
        ><el-collapse-item
          name="prices"
          :title="`价格设置（${form.prices?.length || 0} 条）`"
        >
          <div class="price-toolbar">
            <span class="hint"
              >{{ form.prices.length }} 条价格 · 小范围优先</span
            >
            <div>
              <el-button @click="templateVisible = true">下载模板</el-button
              ><el-button :loading="importBusy" @click="importInput?.click()"
                >导入价格</el-button
              >
            </div>
          </div>
          <input
            ref="importInput"
            type="file"
            accept=".xlsx"
            hidden
            @change="readPriceFile"
          />
          <section
            v-for="(row, index) in form.prices"
            :key="index"
            class="price-rule"
          >
            <div class="rule-heading">
              <strong>价格 {{ Number(index) + 1 }}</strong
              ><el-button
                v-if="form.prices.length > 1"
                link
                type="danger"
                @click="form.prices.splice(index, 1)"
                >移除此价格</el-button
              >
            </div>
            <el-form-item label="适用范围" required
              ><el-select
                v-model="row.scope_type_key"
                @change="changeScope(row)"
                ><el-option
                  v-for="o in scopes"
                  :key="o.value"
                  v-bind="o" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="['grade', 'grade_major'].includes(row.scope_type_key)"
              label="本学年计价年级"
              required
              ><el-select v-model="row.grade_level"
                ><el-option
                  v-for="n in 3"
                  :key="n"
                  :label="`${n}年级`"
                  :value="n" /></el-select
              ><span class="hint"
                >按收费学年、入学年份核对年级，学籍学制优先；未设置学制按3年处理。</span
              ></el-form-item
            >
            <el-form-item
              v-if="['major', 'grade_major'].includes(row.scope_type_key)"
              label="适用专业"
              required
              ><el-select v-model="row.major_id" filterable
                ><el-option
                  v-for="o in options.majors"
                  :key="o.value"
                  v-bind="o" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="row.scope_type_key === 'class'"
              label="适用班级"
              required
              ><el-select v-model="row.class_id" filterable
                ><el-option
                  v-for="o in options.classes"
                  :key="o.value"
                  v-bind="o" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="row.scope_type_key === 'treatment'"
              label="适用待遇名单"
              required
              ><el-select v-model="row.treatment_group_id" filterable
                ><el-option
                  v-for="o in options.treatment_groups"
                  :key="o.value"
                  v-bind="o" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="row.scope_type_key === 'student'"
              label="适用学生"
              required
              ><el-select
                v-model="row.student_id"
                filterable
                remote
                :remote-method="
                  (keyword: string) => emit('searchStudents', keyword)
                "
                ><el-option
                  v-for="o in options.students"
                  :key="o.value"
                  v-bind="o" /></el-select
            ></el-form-item>
            <el-form-item :label="priceLabel" required
              ><el-input-number
                v-model="row.amount"
                :min="0"
                :precision="2"
                :controls="false"
              /><span class="hint"
                >填0表示本范围明确不收费，也计为覆盖完整。</span
              ></el-form-item
            >
            <el-form-item
              v-if="['term', 'month'].includes(form.collection_method_key)"
              :label="
                form.collection_method_key === 'month'
                  ? '第二学期每月（元）'
                  : '第二学期金额（元）'
              "
              ><el-input-number
                v-model="row.second_amount"
                :min="0"
                :precision="2"
                :controls="false"
                placeholder="留空同第一学期"
              /><span class="hint"
                >留空沿用第一学期金额；填0表示第二学期不收费。</span
              ></el-form-item
            >
            <el-form-item
              v-if="form.collection_method_key === 'split'"
              label="第一学期收取（元）"
              ><el-input-number
                v-model="row.first_installment"
                :min="0"
                :max="row.amount"
                :precision="2"
                :controls="false"
                placeholder="留空自动均分"
              /><span class="hint"
                >留空自动均分；第二学期收取全年总额扣除第一期后的金额。</span
              ></el-form-item
            >
          </section>
          <el-button
            :disabled="form.prices?.length >= 200"
            @click="form.prices.push({ ...price(), scope_type_key: 'major' })"
            >添加专业、年级等差异价格</el-button
          >
        </el-collapse-item></el-collapse
      >
      <el-collapse class="mt-4"
        ><el-collapse-item title="减免设置" name="grants">
          <p class="guide">
            全年分两期时，减免按全年总额计算后分摊；其他收费按每期计算。仅缓缴不减免的学生无需在此设置，请在生成本期账单时设置缓缴。
          </p>
          <section
            v-for="(row, index) in form.concessions"
            :key="index"
            class="price-rule"
          >
            <el-form-item label="减免对象" required
              ><el-select
                v-model="row.audience_key"
                @change="row.treatment_group_id = null"
                ><el-option label="勤工俭学学生" value="work_study" /><el-option
                  label="走读学生"
                  value="day" /><el-option
                  label="寄宿学生"
                  value="boarding" /><el-option
                  label="特殊待遇名单"
                  value="treatment" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="row.audience_key === 'treatment'"
              label="待遇名单"
              required
              ><el-select v-model="row.treatment_group_id" filterable
                ><el-option
                  v-for="o in options.treatment_groups"
                  :key="o.value"
                  v-bind="o" /></el-select
            ></el-form-item>
            <el-form-item label="减免方式" required
              ><el-select v-model="row.method_key" @change="row.value = 0"
                ><el-option label="固定金额减免" value="amount" /><el-option
                  label="按原价比例减免"
                  value="percent" /><el-option
                  label="全免"
                  value="full" /></el-select
            ></el-form-item>
            <el-form-item
              v-if="row.method_key !== 'full'"
              :label="
                row.method_key === 'percent'
                  ? '减免比例（%）'
                  : '减免金额（元）'
              "
              required
              ><el-input-number
                v-model="row.value"
                :min="0"
                :max="row.method_key === 'percent' ? 100 : undefined"
                :precision="2"
            /></el-form-item>
            <el-form-item label="减免原因" required
              ><el-input v-model="row.reason" maxlength="500"
            /></el-form-item>
            <el-button
              text
              type="danger"
              @click="form.concessions.splice(index, 1)"
              >移除此减免</el-button
            >
          </section>
          <el-button
            v-if="hasPerms('ar_adjustment:manage')"
            @click="
              form.concessions.push({
                audience_key: 'work_study',
                treatment_group_id: null,
                method_key: 'amount',
                value: 0,
                reason: '',
              })
            "
            >添加减免</el-button
          > </el-collapse-item
        ><el-collapse-item title="其他收费设置（通常无需修改）" name="other"
          ><el-form-item label="退款政策"
            ><el-checkbox v-model="form.is_refundable"
              >允许对本项目办理退款</el-checkbox
            ></el-form-item
          ><el-form-item v-if="form.id" label="后续收费"
            ><el-checkbox v-model="form.is_active"
              >继续安排收费；取消后仍需核对确认，已有账单保留</el-checkbox
            ></el-form-item
          ></el-collapse-item
        ></el-collapse
      >
    </el-form>
    <template #footer
      ><el-button :disabled="busy" @click="visible = false">取消</el-button
      ><el-button type="primary" :loading="busy || importBusy" @click="save">{{
        form.is_supplement ? "保存并核对补充收费" : "保存项目"
      }}</el-button></template
    >
  </el-dialog>
  <el-dialog
    v-model="templateVisible"
    title="下载价格模板"
    width="420px"
    append-to-body
    :close-on-click-modal="!templateBusy"
    :close-on-press-escape="!templateBusy"
    :show-close="!templateBusy"
  >
    <el-form label-position="top" :disabled="templateBusy"
      ><el-form-item label="适用范围"
        ><el-select v-model="templateScope" aria-label="模板适用范围"
          ><el-option
            v-for="scope in templateScopes"
            :key="scope.value"
            v-bind="scope" /></el-select></el-form-item
    ></el-form>
    <template #footer
      ><el-button :disabled="templateBusy" @click="templateVisible = false"
        >取消</el-button
      ><el-button
        type="primary"
        :loading="templateBusy"
        @click="downloadPriceTemplate"
        >下载模板</el-button
      ></template
    >
  </el-dialog>
  <el-dialog
    v-model="importVisible"
    title="导入价格"
    :close-on-click-modal="!importBusy"
    :close-on-press-escape="!importBusy"
    :show-close="!importBusy"
    width="min(900px, 96vw)"
    append-to-body
  >
    <template v-if="importedPrices.length">
      <el-radio-group v-model="importMode"
        ><el-radio value="append">追加到现有价格</el-radio
        ><el-radio value="replace"
          >替换表单中的全部价格</el-radio
        ></el-radio-group
      >
      <p class="guide">
        共
        {{ importedPrices.length }}
        条。仅填入当前表单，保存项目后生效；替换会移除表单内原有价格。
      </p>
      <el-table :data="importedPrices" max-height="400"
        ><el-table-column label="适用范围"
          ><template #default="{ row }">{{
            scopes.find((s) => s.value === row.scope_type_key)?.label
          }}</template></el-table-column
        ><el-table-column prop="grade_level" label="年级" /><el-table-column
          label="适用对象"
          min-width="200"
          ><template #default="{ row }">{{
            ["majors", "classes", "treatment_groups", "students"]
              .flatMap((k) => options[k] || [])
              .find((o) =>
                [
                  row.major_id,
                  row.class_id,
                  row.treatment_group_id,
                  row.student_id,
                ].includes(o.value),
              )?.label || "—"
          }}</template></el-table-column
        ><el-table-column prop="amount" :label="priceLabel"
      /></el-table>
    </template>
    <template #footer
      ><el-button @click="importVisible = false">取消</el-button
      ><el-button
        type="primary"
        :disabled="!importedPrices.length || importBusy"
        @click="applyPriceImport"
        >确认填入价格</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped>
.guide,
.hint {
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.guide {
  margin: 0 0 16px;
  font-size: 14px;
}
.hint {
  font-size: 12px;
  margin-left: 12px;
}
.price-rule {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.rule-heading {
  display: flex;
  justify-content: space-between;
  margin-bottom: 16px;
}
.form-context,
.price-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 20px;
}
.price-toolbar {
  justify-content: space-between;
}
.price-rule {
  background: var(--el-fill-color-extra-light);
  border-radius: 12px;
}
:deep(.el-select) {
  width: 100%;
}
</style>
