<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import dayjs from "dayjs";
import { ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  yearFeeOptions,
  yearFeeSchemes,
  yearFeeDetail,
  createYearFee,
  deleteYearFee,
  removeYearProject,
  confirmYearFee,
  issueYearFee,
} from "@plugins/edu/web/src/api/educationFeeYear";
import FeeYearProjectDialog from "./FeeYearProjectDialog.vue";
import FeePlanDetail from "./FeePlanDetail.vue";
import FeeTreatmentGroups from "./FeeTreatmentGroups.vue";
const route = useRoute();
const title = computed(() => String(route.meta.title || "学年收费安排"));
const canWrite = computed(() =>
  hasPerms(["education:fee:plan", "ar_fee_standard:manage"]),
);
const orgId = ref(""),
  yearId = ref(""),
  copyId = ref("");
const options = ref<any>({
  orgs: [],
  academic_years: [],
  terms: [],
  students: [],
  classes: [],
  majors: [],
  treatment_groups: [],
});
const schemes = ref<any[]>([]),
  data = ref<any>(),
  loading = ref(false),
  busy = ref(false),
  error = ref("");
const projectDialog = ref<InstanceType<typeof FeeYearProjectDialog>>(),
  planDetail = ref<InstanceType<typeof FeePlanDetail>>();
const groupsVisible = ref(false);
const confirmVisible = ref(false),
  confirmPreview = ref<any>(),
  targetProject = ref<string>(),
  onlyNew = ref(false),
  applyPeriod = ref("");
const issueVisible = ref(false),
  issuePreview = ref<any>();
const issueForm = reactive({
  period_key: "",
  bill_date: "",
  due_date: "",
  deferrals: [] as any[],
});
watch(
  issueForm,
  () => {
    issuePreview.value = undefined;
  },
  { deep: true, flush: "sync" },
);
const methods: Record<string, string> = {
  academic_year: "每学年一次",
  term: "每学期一次",
  month: "按月收取",
  split: "全年分两期",
  once: "学期内一次性补收",
};
const audiences: Record<string, string> = {
  all: "本学年全部在读学生",
  grade: "指定年级",
  boarding: "寄宿学生",
  class: "指定班级",
  treatment: "特殊待遇名单",
  student: "指定学生",
};
const money = (v: any) => Number(v || 0).toFixed(2);
const endDate = (value: string) =>
  dayjs(value).subtract(1, "day").format("YYYY-MM-DD");
const year = computed(() =>
  options.value.academic_years.find((y: any) => y.value === yearId.value),
);
const terms = computed(() =>
  options.value.terms
    .filter((t: any) => t.academic_year_id === yearId.value)
    .sort((a: any, b: any) => a.term_no - b.term_no),
);
const periodGroups = computed(() => {
  const semesters = terms.value.map((t: any) => ({
    value: `term:${t.value}`,
    label: `第${t.term_no === 1 ? "一" : "二"}学期 · ${t.label}`,
  }));
  const months: any[] = [];
  if (year.value) {
    let cursor = dayjs(year.value.start_date).startOf("month");
    while (cursor.format("YYYY-MM-DD") <= year.value.end_date) {
      const next = cursor.add(1, "month");
      if (
        terms.value.some(
          (t: any) =>
            t.start_date < next.format("YYYY-MM-DD") &&
            t.end_date >= cursor.format("YYYY-MM-DD"),
        )
      )
        months.push({
          value: `month:${cursor.format("YYYY-MM")}`,
          label: `${cursor.format("YYYY年M月")} · 月费`,
        });
      cursor = next;
    }
  }
  return [
    { label: "学期收费（包含安排在本学期收取的学年项目）", options: semesters },
    { label: "月度收费（整月假期不列出）", options: months },
    {
      label: "补充收费事项",
      options: (data.value?.projects || [])
        .filter((p: any) => p.is_supplement && p.is_active)
        .map((p: any) => ({
          value: `supplement:${p.id}`,
          label: p.project_name,
        })),
    },
  ];
});
const revisionPeriods = computed(() =>
  periodGroups.value.slice(0, 2).flatMap((g) => g.options),
);
let request = 0,
  optionRequest = 0;
async function loadOptions(keyword = "", selectedIds: string[] = []) {
  const version = ++optionRequest;
  try {
    const result = await yearFeeOptions({
      org_id: orgId.value || undefined,
      keyword,
      selected_student_ids: selectedIds.join(","),
    });
    if (version !== optionRequest) return;
    const cached = options.value.students || [];
    options.value = result.data;
    if (keyword || selectedIds.length)
      options.value.students = [
        ...new Map(
          [...cached, ...result.data.students].map((s: any) => [s.value, s]),
        ).values(),
      ];
    if (!orgId.value && result.data.orgs.length === 1) {
      orgId.value = result.data.orgs[0].value;
      await loadOptions();
    }
  } catch (e) {
    error.value = getHttpErrorMessage(e, "收费选项加载失败");
  }
}
async function load() {
  const version = ++request;
  loading.value = true;
  error.value = "";
  data.value = undefined;
  if (!orgId.value) {
    loading.value = false;
    return;
  }
  try {
    const result = await yearFeeSchemes(orgId.value);
    if (version !== request) return;
    schemes.value = result.data.items;
    const current = schemes.value.find(
      (s) => s.academic_year_id === yearId.value,
    );
    if (current) {
      const result = await yearFeeDetail(current.id);
      if (version === request) data.value = result.data;
    }
    if (!copyId.value && year.value)
      copyId.value =
        schemes.value.find((s) =>
          options.value.academic_years.some(
            (y: any) =>
              y.value === s.academic_year_id &&
              y.start_date < year.value.start_date,
          ),
        )?.id || "";
  } catch (e) {
    if (version === request)
      error.value = getHttpErrorMessage(e, "收费安排加载失败");
  } finally {
    if (version === request) loading.value = false;
  }
}
async function changeOrg() {
  yearId.value = "";
  copyId.value = "";
  data.value = undefined;
  await loadOptions();
  chooseCurrentYear();
  await load();
}
function chooseCurrentYear() {
  const today = dayjs().format("YYYY-MM-DD");
  yearId.value =
    options.value.academic_years.find(
      (y: any) => y.start_date <= today && y.end_date >= today,
    )?.value ||
    options.value.academic_years[0]?.value ||
    "";
}
async function create(copy = false) {
  if (!orgId.value || !yearId.value) return;
  if (copy && !copyId.value) {
    message("请选择要复制的学年", { type: "warning" });
    return;
  }
  busy.value = true;
  try {
    await createYearFee({
      org_id: orgId.value,
      academic_year_id: yearId.value,
      scheme_name: `${year.value.label} 学年收费安排`,
      copy_from_id: copy ? copyId.value : null,
    });
    await load();
  } catch (e) {
    message(getHttpErrorMessage(e, "建立失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function editProject(row: any) {
  const selected = [
    ...(row.student_ids || (row.student_id ? [row.student_id] : [])),
    ...row.prices.map((p: any) => p.student_id),
  ].filter(Boolean);
  const ids = [...new Set(selected)];
  for (let i = 0; i < ids.length; i += 500)
    await loadOptions("", ids.slice(i, i + 500));
  projectDialog.value?.open(row);
}
function audienceDetail(row: any) {
  if (row.audience_key === "grade")
    return (row.grade_levels || []).map((v: number) => `${v}年级`).join("、");
  if (row.audience_key === "class")
    return `已选 ${(row.class_ids || []).length} 个班级`;
  if (row.audience_key === "student")
    return `已选 ${(row.student_ids || []).length} 名学生`;
  return "";
}
async function saved(projectId: string, supplement: boolean) {
  await load();
  if (supplement && data.value) await openConfirm(projectId);
}
async function removeProject(row: any) {
  try {
    await ElMessageBox.confirm(
      row.confirmed_revision
        ? "停止本项目后续收费？保存后仍需核对确认，已有账单保留。"
        : "删除这个尚未确认的收费项目？",
      "移除收费项目",
      { type: "warning" },
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    await removeYearProject(
      data.value.scheme.id,
      row.id,
      data.value.scheme.revision,
    );
    await load();
  } catch (e) {
    message(getHttpErrorMessage(e, "操作失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function removeScheme() {
  try {
    await ElMessageBox.confirm(
      "删除本学年收费安排？已有账单历史时不能删除。",
      "删除收费安排",
      { type: "warning" },
    );
  } catch {
    return;
  }
  busy.value = true;
  try {
    await deleteYearFee(data.value.scheme.id, data.value.scheme.revision);
    await load();
  } catch (e) {
    message(getHttpErrorMessage(e, "删除失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function openConfirm(projectId?: string, newStudents = false) {
  targetProject.value = projectId;
  onlyNew.value = newStudents;
  applyPeriod.value = "";
  if (newStudents) {
    const today = new Date();
    const month = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`;
    if (revisionPeriods.value.some((o) => o.value === `month:${month}`))
      applyPeriod.value = `month:${month}`;
  }
  confirmPreview.value = undefined;
  confirmVisible.value = true;
  await confirm(true);
}
async function confirm(preview: boolean) {
  busy.value = true;
  try {
    const result = await confirmYearFee(data.value.scheme.id, {
      expected_revision: data.value.scheme.revision,
      project_id: targetProject.value || null,
      only_new_students: onlyNew.value,
      apply_period_key: applyPeriod.value || null,
      is_preview: preview,
      preview_hash: preview ? undefined : confirmPreview.value?.preview_hash,
    });
    if (preview) confirmPreview.value = result.data;
    else {
      confirmVisible.value = false;
      message("收费安排已确认，尚未生成账单", { type: "success" });
      const supplement = targetProject.value;
      await load();
      if (supplement) openIssue(`supplement:${supplement}`);
    }
  } catch (e) {
    confirmPreview.value = undefined;
    message(getHttpErrorMessage(e, "核对失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function openIssue(key = "") {
  Object.assign(issueForm, {
    period_key: key,
    bill_date: dayjs().format("YYYY-MM-DD"),
    due_date: dayjs().add(30, "day").format("YYYY-MM-DD"),
    deferrals: [],
  });
  issuePreview.value = undefined;
  issueVisible.value = true;
}
async function issue(preview: boolean) {
  if (!issueForm.period_key || !issueForm.bill_date || !issueForm.due_date) {
    message("请选择本次收费期间、账单日期和缴费截止日", { type: "warning" });
    return;
  }
  if (
    issueForm.deferrals.some(
      (rule) =>
        !rule.deferred_until ||
        !rule.reason.trim() ||
        (rule.audience_key === "treatment" && !rule.treatment_group_id),
    )
  ) {
    message("请填写缓缴对象、截止日和核定原因", { type: "warning" });
    return;
  }
  if (
    issueForm.deferrals.some((rule) => rule.deferred_until < issueForm.due_date)
  ) {
    message("缓缴截止日不能早于本次缴费截止日", { type: "warning" });
    return;
  }
  busy.value = true;
  try {
    const result = await issueYearFee(data.value.scheme.id, {
      ...issueForm,
      is_preview: preview,
      preview_hash: preview ? undefined : issuePreview.value?.preview_hash,
    });
    if (preview) issuePreview.value = result.data;
    else {
      issueVisible.value = false;
      message("账单已生成，缴费提醒按已绑定账号发送", { type: "success" });
      await load();
    }
  } catch (e) {
    issuePreview.value = undefined;
    message(getHttpErrorMessage(e, "出账失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function priceSummary(project: any) {
  const count = project.prices?.length || 0;
  const base = project.prices?.find((p: any) => p.scope_type_key === "all");
  if (!base) return `${count}条范围价格，需核对覆盖`;
  let label = `默认 ${money(base.amount)} 元`;
  if (["month", "term"].includes(project.collection_method_key))
    label = `第一学期${project.collection_method_key === "month" ? "每月" : ""}${money(base.amount)}元；第二学期${money(base.second_amount ?? base.amount)}元`;
  if (project.collection_method_key === "split")
    label = `全年${money(base.amount)}元，分两期${money(base.first_installment)} / ${money(Number(base.amount) - Number(base.first_installment))}元`;
  return label + (count > 1 ? `；另有${count - 1}条差异价格` : "");
}
onMounted(async () => {
  await loadOptions();
  chooseCurrentYear();
  await load();
});
</script>
<template>
  <FeeTreatmentGroups v-if="groupsVisible" v-model="groupsVisible" />
  <div v-else class="fee-year-page" v-loading="loading">
    <header>
      <h2>{{ title }}</h2>
      <div class="header-tools">
        <el-button
          v-if="hasPerms('ar_fee_standard:manage')"
          @click="groupsVisible = true"
          >特殊待遇名单</el-button
        >
        <el-button
          v-if="canWrite && data"
          type="danger"
          plain
          :disabled="busy"
          @click="removeScheme"
          >删除本学年安排</el-button
        >
      </div>
    </header>
    <el-form
      class="year-filters"
      label-position="top"
      data-list-context
      :disabled="busy"
    >
      <el-form-item label="学校／校区"
        ><el-select v-model="orgId" @change="changeOrg"
          ><el-option
            v-for="o in options.orgs"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <el-form-item label="收费学年"
        ><el-select
          v-model="yearId"
          @change="
            copyId = '';
            load();
          "
          ><el-option
            v-for="o in options.academic_years"
            :key="o.value"
            v-bind="o" /></el-select
      ></el-form-item>
      <div v-if="year" class="calendar-range">
        <span>学年期间</span
        ><strong>{{ year.start_date }} — {{ year.end_date }}</strong>
      </div>
    </el-form>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
    /><el-button v-if="error" class="mt-3" @click="load">重新加载</el-button>
    <el-empty
      v-if="!orgId || !yearId"
      description="请选择学校和已维护的学年；没有可选学年时请先维护学年与学期。"
    />
    <div v-else-if="!data && !error && !loading" class="empty-setup">
      <el-empty description="本学年尚未建立收费安排" />
      <template v-if="canWrite"
        ><el-button type="primary" :loading="busy" @click="create(false)"
          >建立本学年收费安排</el-button
        >
        <div v-if="schemes.length" class="copy-row">
          <el-select v-model="copyId" placeholder="选择要复制的学年" filterable
            ><el-option
              v-for="s in schemes"
              :key="s.id"
              :label="s.scheme_name"
              :value="s.id" /></el-select
          ><el-button :loading="busy" @click="create(true)">复制建立</el-button>
        </div></template
      >
    </div>
    <template v-if="data">
      <div class="year-state">
        <div>
          <h3>{{ data.scheme.scheme_name }}</h3>
          <span class="small"
            >{{ data.projects.length }} 个收费项目 ·
            {{ terms.length }} 个学期</span
          >
        </div>
        <el-tag
          :type="
            !data.projects.length
              ? 'info'
              : data.scheme.confirmed_revision === data.scheme.revision
                ? 'success'
                : 'warning'
          "
        >
          {{
            !data.projects.length
              ? "尚未添加收费项目"
              : data.scheme.confirmed_revision === data.scheme.revision
                ? "已确认安排"
                : "待核对确认"
          }}
        </el-tag>
      </div>
      <el-steps
        class="fee-steps"
        :active="
          !data.projects.length
            ? 0
            : !data.plan_id ||
                data.scheme.confirmed_revision !== data.scheme.revision
              ? 1
              : 2
        "
        simple
      >
        <el-step title="设置收费项目" /><el-step title="核对并确认" /><el-step
          title="生成本期账单"
        />
      </el-steps>
      <el-alert
        v-if="terms.length < 2"
        title="本学年学期尚未维护完整，请到学年与学期中补齐所需学期日期。"
        type="warning"
        :closable="false"
        class="mb-4"
      />
      <div class="actions">
        <el-button v-if="canWrite" type="primary" @click="projectDialog?.open()"
          >新增常规收费</el-button
        ><el-button
          v-if="canWrite"
          @click="projectDialog?.open(undefined, true)"
          >补充本学期收费</el-button
        ><el-button
          v-if="canWrite"
          :disabled="!data.projects.length || busy"
          @click="openConfirm()"
          >核对并确认常规收费</el-button
        ><el-button
          v-if="canWrite"
          :disabled="!data.plan_id || busy"
          @click="openIssue()"
          >生成本期账单</el-button
        ><el-button
          v-if="data.plan_id"
          @click="planDetail?.open(data.plan_id, 'batches')"
          >出账记录与撤回</el-button
        >
      </div>
      <div class="section-heading">
        <h3>收费项目</h3>
        <el-button
          v-if="canWrite && data.plan_id"
          text
          type="primary"
          @click="openConfirm(undefined, true)"
          >补齐新增学生</el-button
        >
      </div>
      <el-table :data="data.projects" row-key="id" stripe>
        <template #empty
          ><el-empty description="还没有收费项目，请点击「新增常规收费」"
        /></template>
        <el-table-column prop="project_name" label="收费项目" min-width="150" />
        <el-table-column label="收费方式" min-width="150"
          ><template #default="{ row }"
            >{{ methods[row.collection_method_key] }}
            <div
              v-if="row.collection_method_key === 'academic_year'"
              class="small"
            >
              全年费用，安排在第{{ row.collect_term_no }}学期收取
            </div></template
          ></el-table-column
        >
        <el-table-column label="应收费对象" min-width="140"
          ><template #default="{ row }"
            >{{ audiences[row.audience_key] }}
            <div class="small">{{ audienceDetail(row) }}</div></template
          ></el-table-column
        >
        <el-table-column label="价格设置" min-width="230"
          ><template #default="{ row }"
            >{{ priceSummary(row) }}
          </template></el-table-column
        >
        <el-table-column label="状态" min-width="120"
          ><template #default="{ row }">{{
            !row.is_active
              ? row.revision === row.confirmed_revision
                ? "已停止后续收费"
                : "待确认停止"
              : row.revision === row.confirmed_revision
                ? "已确认"
                : "待核对确认"
          }}</template></el-table-column
        >
        <el-table-column label="操作" width="210"
          ><template #default="{ row }"
            ><el-button
              v-if="canWrite"
              link
              type="primary"
              @click="editProject(row)"
              >编辑</el-button
            ><el-button
              v-if="canWrite && row.is_supplement"
              link
              type="primary"
              @click="openConfirm(row.id)"
              >核对补收</el-button
            ><el-button
              v-if="canWrite"
              link
              type="danger"
              @click="removeProject(row)"
              >{{ row.confirmed_revision ? "停止后续" : "删除" }}</el-button
            ></template
          ></el-table-column
        >
      </el-table>
      <el-collapse v-if="data.confirmed_stages?.length">
        <el-collapse-item
          title="查看已确认的收费执行阶段"
          name="confirmed-stages"
        >
          <el-table :data="data.confirmed_stages" size="small">
            <el-table-column prop="project_name" label="项目" />
            <el-table-column prop="valid_from" label="开始执行" />
            <el-table-column label="执行至（不含当日）"
              ><template #default="{ row }">{{
                row.valid_to
              }}</template></el-table-column
            >
            <el-table-column label="状态"
              ><template #default="{ row }">{{
                row.is_active ? "收费" : "停止收费"
              }}</template></el-table-column
            >
            <el-table-column label="核定价格（元）" min-width="200"
              ><template #default="{ row }">{{
                priceSummary(row)
              }}</template></el-table-column
            >
          </el-table>
        </el-collapse-item>
      </el-collapse>
    </template>
    <FeeYearProjectDialog
      v-if="data"
      ref="projectDialog"
      :scheme="data.scheme"
      :options="options"
      @saved="saved"
      @search-students="loadOptions"
    />
    <FeePlanDetail ref="planDetail" @done="load" />
    <el-dialog
      v-model="confirmVisible"
      :title="
        onlyNew
          ? '核对新增学生'
          : targetProject
            ? '核对补充收费'
            : '核对本学年常规收费'
      "
      width="min(1100px, 96vw)"
      :show-close="!busy"
      :close-on-click-modal="!busy"
      :close-on-press-escape="!busy"
      append-to-body
    >
      <p class="guide">
        请核对每位学生的收费项目和金额。如有价格漏填、重复匹配或学期日期未设置，请按下方提示处理。0元和全免无需补填，走读生不收住宿费。确认后只保存收费安排，不会生成账单。
      </p>
      <p v-if="onlyNew" class="guide">
        仅补齐尚无安排的学生，按已确认的各阶段价格执行。月费从所选月份起收取；学年、学期费用保留整期金额，请核对后确认。
      </p>
      <el-form v-if="data?.plan_id" label-width="140px" :disabled="busy"
        ><el-form-item label="本次从何时执行"
          ><el-select
            v-model="applyPeriod"
            placeholder="默认从本学年开始"
            clearable
            @change="confirmPreview = undefined"
            ><el-option
              v-for="o in revisionPeriods"
              :key="o.value"
              v-bind="o" /></el-select
          ><span class="small"
            >只改未出账部分；已有账单的期间须先核对处理。学年或学期项目不能从月中切开调整。</span
          ></el-form-item
        ></el-form
      >
      <template v-if="confirmPreview">
        <el-table :data="confirmPreview.coverage"
          ><el-table-column type="expand"
            ><template #default="{ row }"
              ><el-table :data="row.classes"
                ><el-table-column
                  prop="class_name"
                  label="班级" /><el-table-column
                  prop="expected_count"
                  label="应收费人数" /><el-table-column
                  prop="covered_count"
                  label="已匹配人数" /></el-table></template></el-table-column
          ><el-table-column prop="project_name" label="项目" /><el-table-column
            prop="expected_count"
            label="应覆盖学生" /><el-table-column
            prop="covered_count"
            label="已覆盖学生" /><el-table-column
            prop="error_count"
            label="待补齐/冲突"
        /></el-table>
        <p>
          本次将更新 {{ confirmPreview.student_count }} 名学生、{{
            confirmPreview.arrangement_count
          }}
          条收费安排。{{ confirmPreview.excluded_students.length }}
          名学生按入学年份和学制不属于本学年范围。
        </p>
        <el-alert
          v-if="confirmPreview.error_count"
          :title="`有${confirmPreview.error_count}项问题，请先修正后重新核对。下方最多显示200条。`"
          type="error"
          :closable="false"
        />
        <el-table
          v-if="confirmPreview.errors.length"
          :data="confirmPreview.errors"
          max-height="260"
          ><el-table-column
            prop="class_name"
            label="班级"
            min-width="160" /><el-table-column
            prop="student_name"
            label="学生" /><el-table-column
            prop="project_name"
            label="项目" /><el-table-column
            prop="reason"
            label="需要处理的内容"
            min-width="320"
        /></el-table>
        <el-collapse v-else
          ><el-collapse-item
            :title="`查看金额明细（共${confirmPreview.preview_total}条，展示前200条）`"
            name="details"
            ><el-table :data="confirmPreview.items" max-height="320"
              ><el-table-column
                prop="student_name"
                label="学生" /><el-table-column
                prop="class_name"
                label="班级"
                min-width="160" /><el-table-column
                prop="project_name"
                label="项目" /><el-table-column
                prop="grade_level"
                label="计价年级" /><el-table-column
                prop="amount"
                label="每期原价" /><el-table-column
                prop="waiver_amount"
                label="每期减免" /><el-table-column
                prop="payable_amount"
                label="每期应缴" /></el-table></el-collapse-item
          ><el-collapse-item
            v-if="confirmPreview.excluded_students.length"
            title="查看未纳入本学年的学生"
            name="excluded"
            ><el-table :data="confirmPreview.excluded_students" max-height="240"
              ><el-table-column
                prop="student_name"
                label="学生" /><el-table-column
                prop="student_no"
                label="学号" /><el-table-column
                prop="reason"
                label="原因"
                min-width="320" /></el-table></el-collapse-item
        ></el-collapse>
      </template>
      <template #footer
        ><el-button :disabled="busy" @click="confirmVisible = false"
          >取消</el-button
        ><el-button :loading="busy" @click="confirm(true)">重新核对</el-button
        ><el-button
          type="primary"
          :loading="busy"
          :disabled="!confirmPreview?.can_confirm"
          @click="confirm(false)"
          >确认收费安排（不出账）</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      v-model="issueVisible"
      title="生成本期缴费账单"
      width="min(1000px, 96vw)"
      :show-close="!busy"
      :close-on-click-modal="!busy"
      :close-on-press-escape="!busy"
      append-to-body
    >
      <p class="guide">
        学期收费会包含安排在该学期收取的学年费用；月费单独选择月份。已有账单自动跳过，确认后会向学生、家长和班主任发送缴费消息，并生成班主任待办。
      </p>
      <el-form
        label-width="130px"
        :disabled="busy"
        @change="issuePreview = undefined"
        ><el-form-item label="本次收取什么" required
          ><el-select
            v-model="issueForm.period_key"
            class="w-full"
            placeholder="选择学期、收费月份或补充收费事项"
            @change="issuePreview = undefined"
            ><el-option-group
              v-for="group in periodGroups"
              :key="group.label"
              :label="group.label"
              ><el-option
                v-for="o in group.options"
                :key="o.value"
                v-bind="o" /></el-option-group></el-select></el-form-item
        ><el-form-item label="账单日期" required
          ><el-date-picker
            v-model="issueForm.bill_date"
            value-format="YYYY-MM-DD"
            @change="issuePreview = undefined" /></el-form-item
        ><el-form-item label="缴费截止日" required
          ><el-date-picker
            v-model="issueForm.due_date"
            value-format="YYYY-MM-DD"
            @change="issuePreview = undefined" /></el-form-item
      ></el-form>
      <el-collapse class="issue-deferrals"
        ><el-collapse-item
          :title="`缓缴设置${issueForm.deferrals.length ? '（' + issueForm.deferrals.length + '条）' : ''}`"
          name="deferrals"
        >
          <section
            v-for="(rule, index) in issueForm.deferrals"
            :key="index"
            class="deferral-rule"
          >
            <div class="section-heading">
              <strong>缓缴 {{ index + 1 }}</strong
              ><el-button
                text
                type="danger"
                :disabled="busy"
                @click="issueForm.deferrals.splice(index, 1)"
                >移除</el-button
              >
            </div>
            <el-form label-width="130px" :disabled="busy"
              ><el-form-item label="缓缴对象" required
                ><el-select
                  v-model="rule.audience_key"
                  @change="rule.treatment_group_id = null"
                  ><el-option
                    label="勤工俭学学生"
                    value="work_study" /><el-option
                    label="特殊待遇名单"
                    value="treatment" /></el-select
              ></el-form-item>
              <el-form-item
                v-if="rule.audience_key === 'treatment'"
                label="待遇名单"
                required
                ><el-select v-model="rule.treatment_group_id" filterable
                  ><el-option
                    v-for="o in options.treatment_groups"
                    :key="o.value"
                    v-bind="o" /></el-select
              ></el-form-item>
              <el-form-item label="缓缴截止日" required
                ><el-date-picker
                  v-model="rule.deferred_until"
                  value-format="YYYY-MM-DD"
                  :disabled-date="
                    (date: Date) =>
                      dayjs(date).format('YYYY-MM-DD') < issueForm.due_date
                  "
              /></el-form-item>
              <el-form-item label="核定原因" required
                ><el-input
                  v-model="rule.reason"
                  type="textarea"
                  maxlength="1000"
                  :rows="2" /></el-form-item
            ></el-form>
          </section>
          <el-button
            :disabled="busy || issueForm.deferrals.length >= 100"
            @click="
              issueForm.deferrals.push({
                audience_key: 'work_study',
                treatment_group_id: null,
                deferred_until: '',
                reason: '',
              })
            "
            >添加缓缴对象</el-button
          >
          <p v-if="issueForm.deferrals.length" class="small">
            仅对本次收费学生生效，金额为减免后的全部应缴金额。
          </p>
        </el-collapse-item></el-collapse
      >
      <template v-if="issuePreview"
        ><p>
          本次 {{ issuePreview.count }} 条收费明细，净应收
          {{ money(issuePreview.total_amount) }} 元；已有账单跳过
          {{ issuePreview.skipped_count }} 条。
        </p>
        <div class="issue-deferral-summary">
          <el-tag type="warning" effect="plain"
            >缓缴 {{ issuePreview.deferred_student_count || 0 }} 人</el-tag
          ><span
            >缓缴合计 {{ money(issuePreview.total_deferred_amount) }} 元</span
          >
        </div>
        <el-alert
          v-if="!issuePreview.count"
          title="本期没有可生成的费用。请检查是否已出账、项目是否已确认，或本期属于假期。"
          type="info"
          :closable="false" /><el-table
          :data="issuePreview.items"
          max-height="340"
          ><el-table-column prop="student_name" label="学生" /><el-table-column
            prop="item_name"
            label="收费项目" /><el-table-column
            prop="period_label"
            label="费用归属期间" /><el-table-column
            prop="gross_amount"
            label="原价" /><el-table-column
            prop="waiver_amount"
            label="减免" /><el-table-column
            prop="amount"
            label="本期应缴" /><el-table-column
            prop="deferred_amount"
            label="其中缓缴" /><el-table-column
            prop="deferred_until"
            label="缓缴截止日"
            min-width="120" /><el-table-column
            prop="deferral_reason"
            label="核定原因"
            min-width="160"
            show-overflow-tooltip /></el-table
      ></template>
      <template #footer
        ><el-button :disabled="busy" @click="issueVisible = false"
          >取消</el-button
        ><el-button :loading="busy" @click="issue(true)">预览本期账单</el-button
        ><el-button
          type="primary"
          :loading="busy"
          :disabled="!issuePreview?.count"
          @click="issue(false)"
          >确认生成账单并通知</el-button
        ></template
      >
    </el-dialog>
  </div>
</template>
<style scoped>
.fee-year-page {
  padding: 24px;
  border: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
  border-radius: 14px;
}
h2 {
  font-size: 22px;
  line-height: 30px;
  margin-bottom: 8px;
}
.guide {
  color: var(--el-text-color-secondary);
  line-height: 1.7;
  margin: 0 0 20px;
}
.small {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.actions,
.secondary-actions,
.copy-row,
.year-state {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin: 16px 0;
}
.actions .el-button + .el-button,
.secondary-actions .el-button + .el-button {
  margin-left: 0;
}
.year-state {
  color: var(--el-text-color-secondary);
  font-size: 14px;
}
.empty-setup {
  text-align: center;
}
.copy-row {
  justify-content: center;
}
header,
.header-tools,
.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
header {
  margin-bottom: 24px;
}
.header-tools {
  justify-content: flex-end;
}
.year-filters {
  display: grid;
  grid-template-columns: minmax(200px, 1fr) minmax(200px, 1fr) minmax(
      240px,
      1.2fr
    );
  gap: 20px;
  padding: 20px;
  background: var(--el-fill-color-light);
  border-radius: 10px;
}
.year-filters :deep(.el-form-item) {
  margin: 0;
  min-width: 0;
}
.year-filters :deep(.el-select) {
  width: 100%;
}
.calendar-range {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 10px;
  font-size: 14px;
}
.calendar-range span {
  color: var(--el-text-color-regular);
}
.calendar-range strong {
  font-weight: 500;
}
.year-state {
  justify-content: space-between;
  padding: 8px 0;
}
h3 {
  margin: 0 0 6px;
  font-size: 16px;
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.fee-steps {
  margin: 16px 0 24px;
}
.section-heading {
  margin: 24px 0 12px;
}
@media (max-width: 900px) {
  .year-filters {
    grid-template-columns: 1fr 1fr;
  }
  .calendar-range {
    grid-column: 1 / -1;
  }
}
@media (max-width: 600px) {
  .fee-year-page {
    padding: 16px;
  }
  .year-filters {
    grid-template-columns: 1fr;
  }
  .fee-steps {
    display: none;
  }
}
.deferral-rule {
  padding: 16px;
  margin: 12px 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-extra-light);
}
.issue-deferral-summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin: 12px 0;
}
.issue-deferrals :deep(.el-select) {
  width: 100%;
}
</style>
