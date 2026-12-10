<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getFeeOptions,
  getFeeStandardChoices,
  issueMonthBills,
  issueTermBills,
  type FeeOption,
  type TermBillResult
} from "@plugins/edu/web/src/api/educationFee";

/**
 * 学期批量出账（收费计划页）。
 *
 * - 权限：`education:fee:plan`（后端路由同键）；金额由教育侧算好传给 L2。
 * - 幂等：同一学期重复出账不会重复建单；支持 `dry_run` 先预演。
 */

defineOptions({ name: "TermBillDialog" });

const emit = defineEmits<{ (e: "done"): void }>();

const visible = ref(false);
const submitting = ref(false);
const dryRunning = ref(false);
const loadingOptions = ref(false);
const choiceQuery = reactive({ keyword: "", page: 1, page_size: 20 });
const choiceTotal = ref(0);
const choiceLoading = ref(false);
const choiceRows = ref<any[]>([]);
let choiceRequest = 0;
const typeLabels: Record<string, string> = {
  tuition: "学费",
  accommodation: "住宿费",
  textbook: "教材费",
  agency: "代收费",
  deposit: "押金",
  other: "其他"
};
const classes = ref<FeeOption[]>([]);
const terms = ref<(FeeOption & { is_current?: boolean })[]>([]);
const organizations = ref<FeeOption[]>([]);
const mode = ref<"term" | "month">("term");
const monthly = computed(() => mode.value === "month");
const previewResult = ref<{ key: string; result: TermBillResult }>();

const form = reactive({
  term_id: "",
  org_id: "",
  month: dayjs().format("YYYY-MM"),
  bill_date: dayjs().format("YYYY-MM-DD"),
  due_date: dayjs().add(30, "day").format("YYYY-MM-DD"),
  class_ids: [] as string[],
  apply_prepaid: false,
  // 参与出账的收费项目（含单价）
  lines: [] as {
    fee_item_id: string;
    fee_standard_id: string | null;
    unit_price: number;
    quantity: number;
    description: string;
    enabled: boolean;
    standard_name: string;
    item_type_code: string;
    major_label: string;
  }[]
});

const totalAmount = computed(() =>
  form.lines
    .filter(line => line.enabled)
    .reduce(
      (sum, line) =>
        sum + Number(line.unit_price || 0) * Number(line.quantity || 1),
      0
    )
);
const selectedCount = computed(
  () => form.lines.filter(line => line.enabled).length
);
const currentTerm = computed(() =>
  terms.value.find(term => term.value === form.term_id)
);
const selectedOrg = computed(() => monthly.value ? form.org_id : currentTerm.value?.org_id);
const classOptions = computed(() => classes.value.filter(item => item.org_id === selectedOrg.value));
const periodName = computed(() =>
  monthly.value && form.month ? dayjs(form.month + "-01").format("YYYY年M月")
    : monthly.value ? undefined : currentTerm.value?.label
);

function reset() {
  previewResult.value = undefined;
  Object.assign(form, {
    term_id: terms.value.find(term => term.is_current)?.value || "",
    org_id: organizations.value.length === 1 ? organizations.value[0].value : "",
    month: dayjs().format("YYYY-MM"),
    bill_date: dayjs().format("YYYY-MM-DD"),
    due_date: dayjs().add(30, "day").format("YYYY-MM-DD"),
    class_ids: [],
    apply_prepaid: false
  });
}

async function loadOptions() {
  loadingOptions.value = true;
  ++choiceRequest;
  choiceLoading.value = false;
  form.lines = [];
  form.term_id = "";
  choiceRows.value = [];
  choiceTotal.value = 0;
  try {
    const { data } = await getFeeOptions();
    terms.value = data.terms || [];
    classes.value = data.classes || [];
    organizations.value = data.organizations || [];
    form.lines = [];
    choiceQuery.keyword = "";
    choiceQuery.page = 1;
    choiceRows.value = [];
    reset();
    await loadChoices();
  } catch (error) {
    message(getHttpErrorMessage(error, "出账选项加载失败"), { type: "error" });
  } finally {
    loadingOptions.value = false;
  }
}

async function loadChoices() {
  const request = ++choiceRequest;
  choiceRows.value = [];
  choiceTotal.value = 0;
  if (!(monthly.value ? form.org_id && form.month : form.term_id) || !form.bill_date) {
    choiceLoading.value = false;
    return;
  }
  choiceLoading.value = true;
  try {
    const { data } = await getFeeStandardChoices({
      ...choiceQuery,
      ...(monthly.value
        ? { org_id: form.org_id, month: form.month + "-01" }
        : { term_id: form.term_id }),
      bill_date: form.bill_date
    });
    if (request !== choiceRequest) return;
    choiceRows.value = (data.items || []).map(item => {
      let line = form.lines.find(line => line.fee_standard_id === item.id);
      if (!line) {
        line = {
          fee_item_id: item.fee_item_id,
          fee_standard_id: item.id,
          standard_name: item.standard_name,
          item_type_code: item.item_type_code,
          major_label: item.major_label,
          unit_price: Number(item.unit_price),
          quantity: 1,
          description: item.standard_name,
          enabled: false
        };
        form.lines.push(line);
      }
      return line;
    });
    choiceTotal.value = data.total;
  } catch (error) {
    if (request === choiceRequest)
      message(getHttpErrorMessage(error, "收费标准加载失败"), {
        type: "error"
      });
  } finally {
    if (request === choiceRequest) choiceLoading.value = false;
  }
}
function searchChoices() {
  choiceQuery.page = 1;
  void loadChoices();
}
watch(
  () => [mode.value, form.term_id, form.org_id, form.month, form.bill_date],
  () => {
    form.lines = [];
    choiceQuery.page = 1;
    if (visible.value && !loadingOptions.value) void loadChoices();
  }
);
watch(selectedOrg, () => { form.class_ids = []; });
function selectPage(enabled: boolean) {
  for (const line of choiceRows.value) {
    if (enabled && selectedCount.value >= 50) break;
    line.enabled = enabled;
  }
}

async function open() {
  mode.value = "term";
  visible.value = true;
  await loadOptions();
}

function payload(dryRun: boolean) {
  return {
    bill_date: form.bill_date,
    due_date: form.due_date || null,
    class_ids: form.class_ids.length ? form.class_ids : undefined,
    apply_prepaid: form.apply_prepaid,
    dry_run: dryRun,
    items: form.lines
      .filter(line => line.enabled)
      .map(line => ({
        fee_item_id: line.fee_item_id,
        fee_standard_id: line.fee_standard_id,
        unit_price: line.unit_price,
        quantity: line.quantity,
        description: line.description || null
      }))
  };
}

function issueRequest(dryRun: boolean) {
  const data = payload(dryRun);
  return monthly.value
    ? { mode: "month" as const, data: { ...data, org_id: form.org_id, month: form.month + "-01" } }
    : { mode: "term" as const, data: { ...data, term_id: form.term_id } };
}
const requestKey = computed(() => JSON.stringify(issueRequest(false)));
const currentPreview = computed(() =>
  previewResult.value?.key === requestKey.value ? previewResult.value.result : undefined
);
function issue(dryRun: boolean) {
  const request = issueRequest(dryRun);
  return request.mode === "month" ? issueMonthBills(request.data) : issueTermBills(request.data);
}

function validate() {
  if (!(monthly.value ? form.org_id && form.month : form.term_id)) {
    message(monthly.value ? "请选择学校或校区及账单月份" : "请选择学期", { type: "warning" });
    return false;
  }
  if (selectedCount.value > 50) {
    message("单次最多选择50条收费标准，请分批出账", { type: "warning" });
    return false;
  }
  if (!selectedCount.value) {
    message("请搜索并勾选至少一条收费标准", { type: "warning" });
    return false;
  }
  return true;
}

async function preview() {
  if (!validate()) return;
  const key = requestKey.value;
  previewResult.value = undefined;
  dryRunning.value = true;
  try {
    const { data } = await issue(true);
    previewResult.value = { key, result: data };
    const issued = data.issued_charge_count || 0;
    if (Number(data.charge_count) === 0) {
      // 后端已按（学期、学生、收费项目）出过账，重复点击不会新增应收
      message(
        issued ? `试算：已有 ${issued} 条计费明细，本次没有新增应收。` : "试算：当前条件下没有可新增的应收。",
        { type: "warning", duration: 6000 }
      );
      return;
    }
    message(
      `预演：将影响 ${data.student_count} 名学生，新增 ${data.charge_count} 条计费` +
        (issued ? `（已出账的 ${issued} 条不会重复计费）` : "") +
        `，应收合计 ${Number(data.total_amount).toFixed(2)}`,
      { type: "info", duration: 6000 }
    );
  } catch (error) {
    message(getHttpErrorMessage(error, "预演出账失败"), { type: "error" });
  } finally {
    dryRunning.value = false;
  }
}

async function submit() {
  if (!validate()) return;
  if (monthly.value && !currentPreview.value?.charge_count) return;
  submitting.value = true;
  try {
    const { data } = await issue(false);
    if (data.bill_count === 0) {
      message("本次没有新增账单", {
        type: "warning"
      });
    } else {
      message(
        `出账成功：${data.bill_count} 张账单 / 应收 ${Number(
          data.total_amount
        ).toFixed(2)}`,
        { type: "success" }
      );
    }
    visible.value = false;
    emit("done");
  } catch (error) {
    message(getHttpErrorMessage(error, "出账失败"), { type: "error" });
  } finally {
    submitting.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    title="批量出账"
    width="min(1000px, calc(100vw - 32px))"
    append-to-body
    :close-on-click-modal="false"
  >
    <el-form v-loading="loadingOptions" label-width="110px">
      <el-form-item label="出账方式">
        <el-radio-group v-model="mode">
          <el-radio-button value="term">学期出账</el-radio-button>
          <el-radio-button value="month">月度出账</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <template v-if="monthly">
        <el-form-item label="学校或校区" required>
          <el-select v-model="form.org_id" filterable class="w-full" placeholder="请选择学校或校区">
            <el-option v-for="org in organizations" :key="org.value" :label="org.label" :value="org.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="账单月份" required>
          <el-date-picker v-model="form.month" type="month" value-format="YYYY-MM" class="w-full" />
        </el-form-item>
      </template>
      <el-form-item v-else label="学期" required>
        <el-select
          v-model="form.term_id"
          filterable
          class="w-full"
          placeholder="请选择学期"
        >
          <el-option
            v-for="term in terms"
            :key="term.value"
            :label="term.is_current ? `${term.label}（当前）` : term.label"
            :value="term.value"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="限定班级">
        <el-select
          v-model="form.class_ids"
          multiple
          filterable
          clearable
          collapse-tags
          class="w-full"
          placeholder="留空表示全部在籍学生"
        >
          <el-option
            v-for="item in classOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="出账日期" required>
        <el-date-picker
          v-model="form.bill_date"
          type="date"
          value-format="YYYY-MM-DD"
          class="w-full"
        />
      </el-form-item>
      <el-form-item label="应缴日期">
        <el-date-picker
          v-model="form.due_date"
          type="date"
          value-format="YYYY-MM-DD"
          class="w-full"
        />
      </el-form-item>
      <el-form-item label="预收抵扣">
        <el-switch v-model="form.apply_prepaid" />
        <span class="ml-3 text-xs text-[var(--el-text-color-secondary)]">
          用该账户的预收款自动抵扣本次账单
        </span>
      </el-form-item>
    </el-form>

    <el-divider content-position="left">选择收费标准</el-divider>
    <el-form inline @submit.prevent="searchChoices">
      <el-form-item label="收费标准">
        <el-input
          v-model="choiceQuery.keyword"
          clearable
          placeholder="标准名称 / 项目名称 / 编号"
          @keyup.enter="searchChoices"
        />
      </el-form-item>
      <el-form-item>
        <el-button @click="searchChoices">搜索</el-button>
        <el-button
          @click="
            choiceQuery.keyword = '';
            searchChoices();
          "
          >重置</el-button
        >
      </el-form-item>
    </el-form>
    <div class="mb-3 flex flex-wrap items-center gap-2">
      <el-button
        size="small"
        :disabled="choiceLoading"
        @click="selectPage(true)"
        >勾选本页</el-button
      >
      <el-button size="small" @click="selectPage(false)">取消本页</el-button>
      <span>已选 {{ selectedCount }} 条（切换搜索或分页会保留选择）</span>
      <el-button
        link
        @click="form.lines.forEach(line => (line.enabled = false))"
        >清空选择</el-button
      >
    </div>
    <div
      v-if="selectedCount"
      class="mb-3 flex max-h-24 flex-wrap gap-2 overflow-auto"
    >
      <el-tag
        v-for="line in form.lines.filter(line => line.enabled)"
        :key="line.fee_standard_id!"
        closable
        @close="line.enabled = false"
        >{{ line.standard_name }}</el-tag
      >
    </div>
    <ReListTable
      list-key="TermBillDialog-0"
      :list-controls="false"
      v-loading="choiceLoading"
      :data="choiceRows"
      row-key="fee_standard_id"
      size="small"
      border
      max-height="300"
    >
      <el-table-column width="52">
        <template #default="{ row }">
          <el-checkbox
            v-model="row.enabled"
            :disabled="!row.enabled && selectedCount >= 50"
            :aria-label="`选择${row.standard_name}`"
          />
        </template>
      </el-table-column>
      <el-table-column prop="standard_name" label="收费标准" min-width="180" />
      <el-table-column prop="item_type_code" label="项目类型" width="100">
        <template #default="{ row }">{{
          typeLabels[row.item_type_code] || row.item_type_code
        }}</template>
      </el-table-column>
      <el-table-column
        prop="major_label"
        label="适用专业"
        min-width="150"
        show-overflow-tooltip
      />
      <el-table-column label="单价" width="150">
        <template #default="{ row }">
          <el-input-number
            v-model="row.unit_price"
            :disabled="monthly || !row.enabled"
            :min="0"
            :precision="2"
            :controls="false"
            size="small"
            class="w-full"
          />
        </template>
      </el-table-column>
      <el-table-column label="数量" width="110">
        <template #default="{ row }">
          <el-input-number
            v-model="row.quantity"
            :disabled="monthly || !row.enabled"
            :min="0.01"
            :precision="2"
            :controls="false"
            size="small"
            class="w-full"
          />
        </template>
      </el-table-column>
      <el-table-column prop="unit_price" label="金额" width="120">
        <template #default="{ row }">
          {{
            (Number(row.unit_price || 0) * Number(row.quantity || 1)).toFixed(2)
          }}
        </template>
      </el-table-column>
      <template #list-pagination>
        <ReListPagination
          v-model:current-page="choiceQuery.page"
          :page-size="choiceQuery.page_size"
          :total="choiceTotal"
          @current-change="loadChoices"
        />
      </template>
    </ReListTable>

    <el-alert class="mt-3" type="info" :closable="false" show-icon>
      <template #title>
        「{{ periodName || "-" }}」已选
        {{ selectedCount }} 条标准， 勾选金额合计
        <b>{{ totalAmount.toFixed(2) }}</b>
        元；实际按专业适用范围匹配学生，请先试算核对。
      </template>
    </el-alert>
    <el-alert v-if="currentPreview" class="mt-3" type="info" :closable="false">
      试算结果：{{ currentPreview.student_count }} 人，新增 {{ currentPreview.charge_count }} 条应收，
      已出账而跳过 {{ currentPreview.skipped_student_count || 0 }} 人，应收合计 {{ Number(currentPreview.total_amount).toFixed(2) }} 元。
    </el-alert>

    <template #footer>
      <el-button data-action="neutral" @click="visible = false">取消</el-button>
      <el-button data-action="primary" :loading="dryRunning" :disabled="submitting" @click="preview">试算</el-button>
      <el-button data-action="primary" type="primary" :loading="submitting"
        :disabled="dryRunning || (monthly && !currentPreview?.charge_count)" @click="submit">
        确认出账
      </el-button>
    </template>
  </el-dialog>
</template>
