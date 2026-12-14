<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import dayjs from "dayjs";
import {
  feePlanDetail,
  withdrawFeeBatch,
} from "@plugins/edu/web/src/api/educationFeeManagement";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
const emit = defineEmits<{ done: [] }>();
const visible = ref(false),
  loading = ref(false),
  busy = ref(false),
  error = ref("");
const id = ref(""),
  tab = ref("arrangements"),
  data = ref<any>();
const query = reactive({ keyword: "", page: 1, page_size: 20 });
const withdrawVisible = ref(false),
  selectedBatch = ref<any>(),
  preview = ref<any>();
const batchPage = ref(1),
  batchPageSize = ref(20);
const batchTotal = computed(() => data.value?.batches?.length || 0);
const batchRows = computed(() =>
  (data.value?.batches || []).slice(
    (batchPage.value - 1) * batchPageSize.value,
    batchPage.value * batchPageSize.value,
  ),
);
watch(batchTotal, (total) => {
  batchPage.value = Math.min(
    batchPage.value,
    Math.max(1, Math.ceil(total / batchPageSize.value)),
  );
});
const reason = ref("");
const cycles: Record<string, string> = {
  once: "一次性",
  month: "每月",
  quarter: "每季",
  term: "每学期",
  academic_year: "每学年",
  year: "每12个月",
};
const money = (value: unknown) => Number(value || 0).toFixed(2);
const dateEnd = (value: string) =>
  dayjs(value).subtract(1, "day").format("YYYY-MM-DD");
const time = (value: string) =>
  value ? dayjs(value).format("YYYY-MM-DD HH:mm") : "历史未分批";
let version = 0;
async function load() {
  const current = ++version;
  loading.value = true;
  error.value = "";
  try {
    const result = await feePlanDetail(id.value, { ...query });
    if (current === version) data.value = result.data;
  } catch (e) {
    if (current === version)
      error.value = getHttpErrorMessage(e, "计划内容加载失败");
  } finally {
    if (current === version) loading.value = false;
  }
}
async function open(planId: string, initialTab = "arrangements") {
  batchPage.value = 1;
  id.value = planId;
  data.value = undefined;
  tab.value = initialTab;
  withdrawVisible.value = false;
  preview.value = undefined;
  query.keyword = "";
  query.page = 1;
  visible.value = true;
  await load();
}
function search() {
  query.page = 1;
  void load();
}
function reset() {
  query.keyword = "";
  search();
}
function openWithdraw(batch: any) {
  selectedBatch.value = batch;
  reason.value = "";
  preview.value = undefined;
  withdrawVisible.value = true;
}
watch(
  reason,
  () => {
    preview.value = undefined;
  },
  { flush: "sync" },
);
async function withdraw(isPreview: boolean) {
  if (!reason.value.trim()) {
    message("请填写撤回原因", { type: "warning" });
    return;
  }
  if (!isPreview && !preview.value?.can_withdraw) return;
  busy.value = true;
  try {
    const result = await withdrawFeeBatch(id.value, {
      batch_id: selectedBatch.value.batch_id,
      reason: reason.value.trim(),
      is_preview: isPreview,
    });
    if (isPreview) preview.value = result.data;
    else {
      withdrawVisible.value = false;
      message("本批次已整体撤回，原记录保留，可修正安排后重新出账", {
        type: "success",
      });
      await load();
      emit("done");
    }
  } catch (e) {
    preview.value = undefined;
    message(getHttpErrorMessage(e, "撤回失败，本次未作变更"), {
      type: "error",
    });
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>
<template>
  <el-drawer
    v-model="visible"
    :title="data?.plan?.plan_name || '查看收费计划'"
    size="92%"
    :show-close="!busy"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    append-to-body
  >
    <div v-loading="loading">
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <template v-if="data && !error">
        <p class="guide">
          核对本计划的学生、每期收费和减免；出账有误时，到“出账记录与撤回”预览并撤回整批。停用计划只停止后续出账，不撤回已有账单。
        </p>
        <el-descriptions :column="3" border class="mb-4">
          <el-descriptions-item label="执行期间"
            >{{ data.plan.valid_from }} 至
            {{ dateEnd(data.plan.valid_to) }}</el-descriptions-item
          >
          <el-descriptions-item label="计价年级">{{
            data.plan.pricing_grade_level
              ? `${data.plan.pricing_grade_level}年级`
              : "保存计划时的学生当前年级"
          }}</el-descriptions-item>
          <el-descriptions-item label="计划状态">{{
            data.plan.is_active ? "生效中" : "已停用"
          }}</el-descriptions-item>
          <el-descriptions-item label="覆盖范围"
            >{{ data.student_count }} 名学生 /
            {{ data.arrangement_count }} 条收费安排</el-descriptions-item
          >
        </el-descriptions>
        <el-tabs v-model="tab">
          <el-tab-pane label="学生与收费内容" name="arrangements">
            <p class="guide">
              下表为保存计划时核定的每期金额，并非整个计划的累计金额。修改收费标准不会自动修改本计划中的已核定金额。
            </p>
            <el-form inline @submit.prevent="search">
              <el-form-item label="学生"
                ><el-input
                  v-model="query.keyword"
                  clearable
                  placeholder="姓名或学号"
                  @keyup.enter="search"
              /></el-form-item>
              <el-form-item
                ><el-button type="primary" @click="search">查询</el-button
                ><el-button @click="reset">重置</el-button></el-form-item
              >
            </el-form>
            <el-table :data="data.items" row-key="id" stripe>
              <el-table-column
                prop="student_name"
                label="学生"
                min-width="110"
              />
              <el-table-column prop="student_no" label="学号" min-width="120" />
              <el-table-column
                prop="class_name"
                label="当前班级"
                min-width="180"
              />
              <el-table-column
                prop="item_name"
                label="收费项目"
                min-width="110"
              />
              <el-table-column
                prop="standard_name_snapshot"
                label="采用标准"
                min-width="180"
              />
              <el-table-column label="收费周期" width="110"
                ><template #default="{ row }">{{
                  cycles[row.billing_cycle_code] || row.billing_cycle_code
                }}</template></el-table-column
              >
              <el-table-column label="每期原价" width="120"
                ><template #default="{ row }">{{
                  money(row.amount_snapshot)
                }}</template></el-table-column
              >
              <el-table-column label="每期减免" width="120"
                ><template #default="{ row }">{{
                  money(row.waiver_amount)
                }}</template></el-table-column
              >
              <el-table-column label="每期应缴" width="120"
                ><template #default="{ row }">{{
                  money(row.payable_amount)
                }}</template></el-table-column
              >
              <el-table-column label="每期缓缴" width="120"
                ><template #default="{ row }">{{
                  money(row.deferred_amount)
                }}</template></el-table-column
              >
              <el-table-column label="是否收费" width="100"
                ><template #default="{ row }">{{
                  row.is_applicable ? "收费" : "不适用，不收费"
                }}</template></el-table-column
              >
              <el-table-column label="安排有效期间" min-width="220"
                ><template #default="{ row }"
                  >{{ row.valid_from }} 至 {{ dateEnd(row.valid_to) }}</template
                ></el-table-column
              >
              <el-table-column
                prop="deferred_until"
                label="缓缴截止日"
                min-width="120"
              />
              <el-table-column
                prop="reason"
                label="减免/缓缴说明"
                min-width="180"
              />
            </el-table>
            <el-pagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="data.total"
              :page-sizes="[20, 50, 100]"
              layout="total, sizes, prev, pager, next"
              @current-change="load"
              @size-change="search"
            />
          </el-tab-pane>
          <el-tab-pane label="出账记录与撤回" name="batches">
            <p class="guide">
              每次正式出账为一批。整批撤回会作废账单并释放收费期间，原账单和减免记录保留；已发生收款、预收抵扣或退款业务的批次不能整体撤回。月份选错可重新选择期间出账；标准或对象大范围有误，可停用原计划后重建。少数学生金额有误，可到学生收费详情核定个人安排后重出。
            </p>
            <el-table :data="batchRows" stripe>
              <el-table-column type="expand"
                ><template #default="{ row }"
                  ><el-table :data="row.contents" size="small"
                    ><el-table-column
                      prop="item_name"
                      label="收费项目"
                    /><el-table-column
                      prop="period_label"
                      label="收费期间"
                      min-width="220"
                    /><el-table-column
                      prop="student_count"
                      label="明细数"
                    /><el-table-column label="应收金额（元）"
                      ><template #default="{ row: detail }">{{
                        money(detail.amount)
                      }}</template></el-table-column
                    ></el-table
                  ></template
                ></el-table-column
              >
              <el-table-column label="收费项目" min-width="220"
                ><template #default="{ row }">{{
                  row.item_names?.join("、") || "历史收费"
                }}</template></el-table-column
              >
              <el-table-column label="出账期间" min-width="220"
                ><template #default="{ row }"
                  ><div v-for="label in row.period_labels" :key="label">
                    {{ label }}
                  </div></template
                ></el-table-column
              >
              <el-table-column
                prop="student_count"
                label="收费人数"
                width="100"
              />
              <template #empty
                ><el-empty description="本计划尚未出账；可以在计划列表删除。"
              /></template>
              <el-table-column label="出账时间" min-width="170"
                ><template #default="{ row }">{{
                  time(row.created_at)
                }}</template></el-table-column
              >

              <el-table-column
                prop="bill_date"
                label="账单日期"
                min-width="120"
              />
              <el-table-column
                prop="due_date"
                label="缴费截止日"
                min-width="120"
              />
              <el-table-column prop="count" label="收费明细数" width="120" />
              <el-table-column label="出账净应收（元）" min-width="150"
                ><template #default="{ row }">{{
                  money(row.amount)
                }}</template></el-table-column
              >
              <el-table-column label="状态" width="100"
                ><template #default="{ row }">{{
                  row.withdrawn_at ? "已撤回" : "已出账"
                }}</template></el-table-column
              >
              <el-table-column
                prop="withdrawal_reason"
                label="撤回原因"
                min-width="160"
              />
              <el-table-column label="操作" width="130"
                ><template #default="{ row }"
                  ><el-button
                    v-if="
                      hasPerms(['education:fee:plan', 'ar_bill:manage']) &&
                      !row.withdrawn_at &&
                      row.active_count
                    "
                    link
                    type="danger"
                    @click="openWithdraw(row)"
                    >预览整批撤回</el-button
                  ></template
                ></el-table-column
              >
            </el-table>
            <el-pagination
              v-model:current-page="batchPage"
              v-model:page-size="batchPageSize"
              :total="batchTotal"
              :page-sizes="[10, 20, 50]"
              layout="total, sizes, prev, pager, next"
              @size-change="batchPage = 1"
            />
          </el-tab-pane>
        </el-tabs>
      </template>
    </div>
  </el-drawer>
  <el-dialog
    v-model="withdrawVisible"
    title="整批撤回出账"
    width="720px"
    :show-close="!busy"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    append-to-body
  >
    <el-descriptions :column="1" border class="mb-4"
      ><el-descriptions-item label="收费项目">{{
        selectedBatch?.item_names?.join("、") || "历史收费"
      }}</el-descriptions-item
      ><el-descriptions-item label="收费期间">{{
        selectedBatch?.period_labels?.join("；")
      }}</el-descriptions-item
      ><el-descriptions-item label="收费人数"
        >{{ selectedBatch?.student_count }} 人</el-descriptions-item
      ></el-descriptions
    >
    <p class="guide">
      {{
        selectedBatch?.is_legacy
          ? "旧记录没有可靠批次信息，本次处理该计划全部历史未分批记录。"
          : "本次仅处理所选出账批次。"
      }}先填写原因并预览，系统会检查是否有资金记录；任一账单不符合条件，整批均不撤回。
    </p>
    <el-form label-width="100px" :disabled="busy"
      ><el-form-item label="撤回原因" required
        ><el-input
          v-model="reason"
          type="textarea"
          :rows="3"
          maxlength="1000"
          show-word-limit
          placeholder="例如：误选了收费月份，需撤回后重新出账" /></el-form-item
    ></el-form>
    <template v-if="preview">
      <el-alert
        :type="preview.can_withdraw ? 'warning' : 'error'"
        :closable="false"
        :title="
          preview.can_withdraw
            ? `将撤回 ${preview.bill_count} 张账单、${preview.count} 条收费明细，净应收 ${money(preview.amount)} 元。确认后这些费用不再计入未收，可重新出账。`
            : '本批次存在不能撤回的账单，本次不会撤回任何账单。'
        "
      />
      <el-table
        v-if="preview.blockers?.length"
        :data="preview.blockers"
        max-height="300"
        ><el-table-column
          prop="student_name"
          label="学生"
          min-width="100" /><el-table-column
          prop="bill_no"
          label="账单号"
          min-width="170" /><el-table-column
          prop="reason"
          label="不能撤回的原因"
          min-width="300"
      /></el-table>
    </template>
    <template #footer
      ><el-button :disabled="busy" @click="withdrawVisible = false"
        >取消</el-button
      ><el-button :loading="busy" @click="withdraw(true)"
        >预览撤回范围</el-button
      ><el-button
        type="danger"
        :loading="busy"
        :disabled="!preview?.can_withdraw"
        @click="withdraw(false)"
        >确认整体撤回</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped>
.guide {
  margin: 0 0 16px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}
.el-pagination {
  margin-top: 16px;
}
</style>
