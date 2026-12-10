<script setup lang="ts">
import { computed, onScopeDispose, reactive, ref, watch } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { applicationOptions, flattenOptions, listApplications, saveApplication, cancelApplication,
  enrollmentProgressLabels, type Application, type ApplicationBody, type AdmissionOptions,
} from "@plugins/edu/miniprogram/src/api/eduAdmission";
import { hasPermission, confirmAction, showApiError } from "@/utils/permissions";
import AdmissionPicker from "@plugins/edu/miniprogram/src/pages/admissions-info/components/AdmissionPicker.vue";
import { dateKey } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
const rows = ref<Application[]>([]), options = ref<AdmissionOptions>({ campaign: [] });
const page = ref(1), total = ref(0), loading = ref(false), saving = ref(false), error = ref("");
const keyword = ref(""), editing = ref<Application | null>(null), showForm = ref(false);
const enrollmentProgress = ref("");
const campaignFilter = ref("");
const optionsLoading = ref(false);
const optionsError = ref("");
const expandedId = ref("");
const canCreate = computed(() => hasPermission("admission_application:create"));
const enrollmentProgressOptions = Object.entries(enrollmentProgressLabels).map(([value, label]) => ({ value, label }));
let listRequest = 0;
let appliedFilters: Parameters<typeof listApplications>[1] = {};
let searchTimer: ReturnType<typeof setTimeout> | undefined;
function defaults(): ApplicationBody { return {
  recruitment_source: "",
  guardian_name: "", guardian_mobile: "",
  enrollment_progress_code: "interested",
  org_id: "", full_name: "", campaign_id: "", major_id: "", teacher_id: null, term_id: null, gender_code: null,
  mobile: "", identity_no: "", email: null, cohort: new Date().getFullYear(), applied_at: new Date().toISOString(),
  residence_type_code: null, category_code: null, requested_tuition_reduction: "0",
}; }
const form = reactive<ApplicationBody>(defaults());
const applicationDate = computed(() => form.applied_at ? dateKey(new Date(form.applied_at)) : "");
const organizations = computed(() => flattenOptions(options.value.organization));
const plans = computed(() => options.value.campaign.filter(p => p.org_id === form.org_id));
const selectedPlan = computed(() => plans.value.find(p => p.id === form.campaign_id));
const majors = computed(() => (options.value.major || []).filter(m => m.org_id === form.org_id && selectedPlan.value?.quotas.some(q => q.major_id === m.value)));
const teachers = computed(() => (options.value.admissionsTeacher || []).filter(t => t.org_id === form.org_id));
const terms = computed(() => (options.value.term || []).filter(t => t.org_id === form.org_id && t.academic_year_id === selectedPlan.value?.academic_year_id));
const quota = computed(() => selectedPlan.value?.quotas.find(q => q.major_id === form.major_id));
watch(() => form.org_id, () => {
  if (!plans.value.some(p => p.id === form.campaign_id)) form.campaign_id = "";
  if (!teachers.value.some(t => t.value === form.teacher_id)) form.teacher_id = null;
});
watch(() => form.campaign_id, () => {
  if (!majors.value.some(m => m.value === form.major_id)) form.major_id = "";
  if (!terms.value.some(t => t.value === form.term_id)) form.term_id = null;
});
const label = (key: string, value: string | null | undefined) => flattenOptions(options.value[key]).find(o => o.value === value)?.label || "—";
async function load(append = false) {
  if (!hasPermission("admission_application:list")) return;
  if (append && loading.value) return;
  const request = ++listRequest;
  if (!append) {
    expandedId.value = "";
    rows.value = []; total.value = 0;
  }
  loading.value = true; error.value = "";
  try {
    const result = await listApplications(append ? page.value + 1 : 1, appliedFilters);
    if (request !== listRequest) return;
    rows.value = append ? [...rows.value, ...result.items] : result.items;
    total.value = result.total; page.value = result.page;
  } catch (e) {
    if (request !== listRequest) return;
    error.value = e instanceof Error ? e.message : "加载失败";
    if (!append) { rows.value = []; total.value = 0; }
  } finally { if (request === listRequest) loading.value = false; }
}
function search() {
  clearTimeout(searchTimer);
  appliedFilters = {
    keyword: keyword.value.trim() || undefined,
    enrollment_progress_code: enrollmentProgress.value || undefined,
    campaign_id: campaignFilter.value || undefined,
  };
  return load();
}
watch(keyword, () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => void search(), 300);
}, { flush: "sync" });
onScopeDispose(() => clearTimeout(searchTimer));
async function loadOptions() {
  if (optionsLoading.value) return;
  optionsLoading.value = true;
  optionsError.value = "";
  try { options.value = await applicationOptions(); }
  catch (e) { optionsError.value = e instanceof Error ? e.message : "招生选项加载失败"; }
  finally { optionsLoading.value = false; }
}
async function refresh() {
  if (showForm.value) return;
  if (!hasPermission("admission_application:list")) { rows.value = []; error.value = "没有招生申请查看权限"; return; }
  await Promise.all([loadOptions(), load()]);
}
onShow(refresh);
function open(row?: Application) {
  if (saving.value || loading.value || optionsLoading.value || optionsError.value) return;
  editing.value = row || null;
  Object.assign(form, defaults());
  if (row) for (const key of Object.keys(defaults()) as (keyof ApplicationBody)[]) Object.assign(form, { [key]: row[key] });
  else if (organizations.value.length === 1) form.org_id = organizations.value[0]!.value;
  form.identity_no = "";
  showForm.value = true;
  uni.pageScrollTo({ scrollTop: 0, duration: 0 });
}
function closeForm() { showForm.value = false; form.identity_no = ""; }
function changeApplicationDate(value: string | number | number[]) {
  if (typeof value === "string" && value !== applicationDate.value) {
    form.applied_at = new Date(value + "T00:00:00").toISOString();
  }
}
async function submit() {
  if (saving.value) return;
  const guardianName = (form.guardian_name || "").trim();
  const guardianMobile = (form.guardian_mobile || "").replace(/\s/g, "");
  if (Boolean(guardianName) !== Boolean(guardianMobile) || (guardianMobile && !/^1\d{10}$/.test(guardianMobile)) || (guardianMobile && guardianMobile === (form.mobile || "").replace(/\s/g, ""))) {
    showApiError(new Error("请成对填写家长姓名和有效手机号，且不能使用学生本人手机号"));
    return;
  }
  const cohort = Number(form.cohort);
  const missing = [
    !form.full_name.trim() && "姓名",
    form.enrollment_progress_code === "awaiting_payment" && !(form.identity_no || "").trim() && !editing.value?.identity_no_masked && "身份证号",
    editing.value?.can_edit_progress && !["interested", "awaiting_payment"].includes(form.enrollment_progress_code || "") && "入学进度",
    !form.org_id && "学校",
    !form.campaign_id && "招生名额",
    !form.major_id && "意向专业",
    !form.mobile?.trim() && "学生手机号",
    !form.teacher_id && "招生老师",
    !form.gender_code && "性别",
    !form.residence_type_code && "意向住宿",
    !form.term_id && "意向学期",
    (!Number.isInteger(cohort) || cohort < 2000 || cohort > 2200) && "届（入学年份）",
  ].filter(Boolean);
  if (missing.length) { showApiError(new Error(`请填写：${missing.join("、")}`)); return; }
  if (!/^1[0-9]{10}$/.test((form.mobile || "").replace(/\s/g, ""))) { showApiError(new Error("请输入以 1 开头的 11 位学生手机号")); return; }
  if (form.residence_type_code === "boarding" && !["male", "female"].includes(form.gender_code || "")) {
    showApiError(new Error("选择寄宿时，性别请选择男或女，以便分配宿舍"));
    return;
  }
  if (!/^\d+(\.\d{1,2})?$/.test(String(form.requested_tuition_reduction))) { showApiError(new Error("申请减免金额应为非负数，最多两位小数")); return; }

  saving.value = true;
  try {
    const { enrollment_progress_code, ...details } = form;
    details.guardian_name = guardianName || null;
    details.guardian_mobile = guardianMobile || null;
    await saveApplication({ ...details, ...(editing.value?.can_edit_progress ? { enrollment_progress_code } : {}), full_name: form.full_name.trim(), mobile: (form.mobile || "").replace(/\s/g, ""),
      cohort, teacher_id: form.teacher_id || null, term_id: form.term_id,
      gender_code: form.gender_code || null, residence_type_code: form.residence_type_code || null,
      ...(editing.value
        ? { expected_updated_at: editing.value.updated_at }
        : {}),
    }, editing.value?.id);
    closeForm(); uni.showToast({ title: "已保存", icon: "success" }); await refresh();
  } catch (e) { showApiError(e); options.value = await applicationOptions().catch(() => options.value); }
  finally { saving.value = false; }
}
async function cancel(row: Application) {
  if (saving.value || !await confirmAction("取消报名", `确定取消${row.full_name}的申请？取消后释放招生名额。`)) return;
  saving.value = true;
  try { await cancelApplication(row); await refresh(); } catch (e) { showApiError(e); } finally { saving.value = false; }
}
</script>
<template>
  <view class="page-shell admission-page" :class="{ 'admission-page--footer': showForm || canCreate }">
    <template v-if="!showForm">
      <view class="card admission-card">
        <input v-model="keyword" class="input filter-keyword" maxlength="128" placeholder="输入学生姓名或申请单号" confirm-type="search" @confirm="search" />
        <view class="filter-grid">
          <AdmissionPicker v-model="campaignFilter" :options="options.campaign" label="招生名额" empty-label="全部名额" :disabled="optionsLoading || !!optionsError" compact @update:model-value="search()" />
          <AdmissionPicker v-model="enrollmentProgress" :options="enrollmentProgressOptions" label="入学进度" empty-label="全部进度" compact @update:model-value="search()" />
        </view>
        <text v-if="optionsError" class="hint error option-error" @tap="loadOptions">{{ optionsError }}（点击重试）</text>
      </view>
      <text v-if="rows.length" class="hint filter-result">共 {{ total }} 条申请</text>
      <view v-if="error || !rows.length" class="card admission-card">
        <text v-if="error" class="error" @tap="load(rows.length > 0)">{{ error }}（点击重试）</text>
        <text v-else class="hint">{{ loading ? '加载中…' : '暂无符合条件的招生申请' }}</text>
      </view>
      <view v-for="row in rows" :key="row.id" class="card admission-card">
        <view class="heading">
          <text class="title-md">{{ row.full_name }}</text>
          <text class="chip" :class="{ 'chip--success': row.enrollment_progress_code === 'enrolled', 'chip--muted': row.enrollment_progress_code === 'cancelled' }">{{ enrollmentProgressLabels[row.enrollment_progress_code] }}</text>
        </view>
        <text class="hint">{{ row.application_no }} · {{ label('major', row.major_id) }}</text>
        <view v-if="expandedId === row.id" class="detail">
          <text class="hint">招生名额：{{ label('campaign', row.campaign_id) }}</text>
          <text class="hint">意向学期：{{ label('term', row.term_id) }}</text>
          <text class="hint">申请日期：{{ dateKey(new Date(row.applied_at)) }} · {{ row.cohort }} 届</text>
          <text class="hint">招生老师：{{ label('admissionsTeacher', row.teacher_id) }}</text>
          <text class="hint">招生来源：{{ row.recruitment_source || '—' }}</text>
          <text class="hint">学生手机号：{{ row.mobile || '—' }}</text>
          <text class="hint">家长姓名：{{ row.guardian_name || '—' }}</text>
          <text class="hint">家长手机号：{{ row.guardian_mobile || '—' }}</text>
          <text class="hint">意向住宿：{{ label('edu_adm_residence_type', row.residence_type_code) }}</text>
          <text class="hint">缴费：{{ row.is_payment_confirmed ? '已缴清' : row.payment_problem || '尚未缴清' }}</text>
        </view>
        <view class="actions">
          <button class="btn-sm btn-secondary" @tap="expandedId = expandedId === row.id ? '' : row.id">{{ expandedId === row.id ? '收起详情' : '查看详情' }}</button>
          <template v-if="['interested', 'submitted'].includes(row.status_code) && row.enrollment_progress_code !== 'enrolled'">
          <button v-if="hasPermission('admission_application:update')" class="btn-sm btn-ghost" :disabled="saving || loading || optionsLoading || !!optionsError" @tap="open(row)">编辑</button>
          <button v-if="hasPermission('admission_application:delete')" class="btn-sm btn-danger" :disabled="saving" @tap="cancel(row)">取消报名</button>
          </template>
        </view>
      </view>
      <button class="btn-sm btn-ghost load-more" v-if="rows.length && rows.length < total" :disabled="loading" @tap="load(true)">{{ loading ? '加载中…' : '加载更多' }}</button>
      <view v-if="canCreate" class="footer"><button class="btn-primary" :disabled="loading || optionsLoading || !!optionsError" @tap="open()">新增申请</button></view>
    </template>
    <template v-else>
      <view class="card admission-card">
      <text class="title-md">{{ editing ? '编辑申请' : '新增申请' }}</text>
      <AdmissionPicker v-if="editing" :model-value="form.enrollment_progress_code || null" @update:model-value="value => form.enrollment_progress_code = value as Application['enrollment_progress_code']" :options="editing.can_edit_progress ? enrollmentProgressOptions.filter(item => ['interested', 'awaiting_payment'].includes(item.value)) : enrollmentProgressOptions.filter(item => item.value === editing?.enrollment_progress_code)" label="入学进度" required :disabled="!editing.can_edit_progress" />
      <text class="section-label">招生安排</text>
      <AdmissionPicker v-model="form.org_id" :options="organizations" label="学校" required />
      <AdmissionPicker v-model="form.campaign_id" :options="plans" label="招生名额" required />
      <AdmissionPicker v-model="form.major_id" :options="majors" label="意向专业" required />
      <text v-if="quota" class="hint">名额 {{ quota.quota }} · 已占 {{ quota.used_count }} · 剩余 {{ quota.remaining_count }}（提交时再次校验）</text>
      <AdmissionPicker v-model="form.teacher_id" :options="teachers" label="招生老师" required />
      <text class="field-label">招生来源（可选）</text><input v-model="form.recruitment_source" class="input" maxlength="255" placeholder="自由填写，如毕业学校、老生推荐、到校咨询" />
      <AdmissionPicker v-model="form.term_id" :options="terms" label="意向学期" required />
      <text class="field-label"><text class="error">* </text>申请日期</text>
      <picker mode="date" :value="applicationDate" :disabled="saving" @change="changeApplicationDate($event.detail.value)">
        <view class="input">{{ applicationDate }}</view>
      </picker>
      <text class="section-label">学生信息</text>
      <text class="field-label">身份证号{{ form.enrollment_progress_code === 'awaiting_payment' ? ' *' : '（可选）' }}</text><input v-model="form.identity_no" class="input" maxlength="18" :placeholder="editing?.identity_no_masked || '进入待缴费时须补齐'" />
      <text class="field-label"><text class="error">* </text>姓名</text><input v-model="form.full_name" class="input" maxlength="128" placeholder="学生姓名" />
      <AdmissionPicker v-model="form.gender_code" :options="options.md_gender || []" label="性别" required />
      <text class="field-label"><text class="error">* </text>学生手机号</text><input v-model="form.mobile" class="input" type="number" maxlength="11" placeholder="请输入学生本人手机号" />
      <text class="field-label">家长姓名（可选）</text><input v-model="form.guardian_name" class="input" maxlength="128" placeholder="与家长手机号一并填写" />
      <text class="field-label">家长手机号（可选）</text><input v-model="form.guardian_mobile" class="input" type="number" maxlength="11" placeholder="入学时用于开通或关联家长账号" />
      <text class="field-label"><text class="error">* </text>届（入学年份）</text>
      <input v-model.number="form.cohort" class="input" type="number" maxlength="4" placeholder="例如 2026" />
      <AdmissionPicker v-model="form.residence_type_code" :options="options.edu_adm_residence_type || []" label="意向住宿" required />
      </view>
      <view class="card admission-card">
      <text class="title-md">入学缴费</text>
      <text class="hint">保存申请不自动出账。请在PC招生核算中核定应收、登记收款和减免抵扣；招生登记缴清后才可入学。申请减免须经核定后录入核算。</text>
      <text v-if="editing" class="hint">缴费状态：{{ editing.is_payment_confirmed ? '已缴清' : '尚未缴清' }}，以本学年招生收费登记为准。</text>
      <text class="field-label">申请学费减免（元）</text><input v-model="form.requested_tuition_reduction" class="input" type="digit" />

      </view>
      <view class="footer">
        <button class="btn-ghost" :disabled="saving" @tap="closeForm">返回列表</button>
        <button class="btn-primary" :loading="saving" :disabled="saving" @tap="submit">保存申请</button>
      </view>
    </template>
  </view>
</template>
<style scoped lang="scss">
@use "./admission-page";
.filter-keyword { min-height: 72rpx; }
.filter-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16rpx; margin-top: 18rpx; }
.filter-result { margin: -4rpx 4rpx 12rpx; }
.option-error { margin-top: 12rpx; }
.section-label { display: block; margin-top: 24rpx; color: var(--hq-primary-dark); font-weight: 600; }
</style>
