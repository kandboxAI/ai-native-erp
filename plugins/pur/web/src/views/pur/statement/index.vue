<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import ListPagination from "@/components/ListPagination/index.vue";
import ActionButton from "@/components/ActionButton/index.vue";
import {
  statementOptions,
  getCycle,
  saveCycle,
  statements,
  createBill,
  getBill,
  updateBill,
  type Parties,
  type StatementOptions,
  type Statement,
  type Charge,
  type Bill,
  type Cycle,
} from "@plugins/pur/web/src/api/pur";
import PartiesDialog from "./PartiesDialog.vue";
import Sheet from "./Sheet.vue";
const choosing = ref(false);
defineOptions({ name: "PurStatement" });
const manage = hasPerms("pur:order:manage");
const options = ref<StatementOptions>(),
  org = ref(""),
  supplier = ref(""),
  dates = ref<string[]>([]),
  kind = ref("all"),
  date = ref("");
const policy = ref<Cycle>(),
  setting = ref(false),
  cutoff = ref(31),
  days = ref(3);
const tab = ref("items"),
  page = ref(1),
  size = ref(10),
  loading = ref(false),
  busy = ref(false);
const items = ref<Charge[]>([]),
  records = ref<Statement[]>([]),
  checked = ref<string[]>([]),
  detail = ref<Bill>();
const params = () => ({ org_id: org.value, supplier_id: supplier.value });
const period = () => ({
  ...params(),
  start_on: dates.value?.[0],
  end_on: dates.value?.[1],
  kind: kind.value,
});
const visibleRows = computed(() =>
  items.value.slice((page.value - 1) * size.value, page.value * size.value),
);
const keys = computed(() =>
  Array.from(new Set(items.value.map((r) => r.selection))),
);
const total = computed(() => {
  const selected = new Set(checked.value);
  const cents = items.value.reduce(
    (n, r) =>
      selected.has(r.selection) ? n + BigInt(r.amount.replace(".", "")) : n,
    BigInt(0),
  );
  return cents.toString().padStart(3, "0").replace(/(..)$/, ".$1");
});
const fail = (e: unknown) =>
  ElMessage.error(getHttpErrorMessage(e, "供应商对账操作失败"));
let seq = 0;
function clear() {
  seq++;
  loading.value = false;
  page.value = 1;
  items.value = [];
  records.value = [];
  checked.value = [];
}
function reset() {
  clear();
  supplier.value = "";
  dates.value = [];
  kind.value = "all";
  policy.value = undefined;
  date.value = options.value?.today || "";
  org.value = options.value?.org_id || options.value?.orgs[0]?.id || "";
}
async function query() {
  clear();
  if (!org.value || !supplier.value || !dates.value?.length)
    return ElMessage.warning("请选择组织、供应商和对账期限");
  const id = seq;
  loading.value = true;
  try {
    const result = await statements(period());
    if (seq !== id) return;
    items.value = result.items;
    records.value = result.records;
  } catch (e) {
    fail(e);
  } finally {
    if (id === seq) loading.value = false;
  }
}
async function choose() {
  clear();
  policy.value = undefined;
  dates.value = [];
  if (!supplier.value || !org.value) return;
  const id = seq;
  try {
    const c = await getCycle(params());
    if (id !== seq) return;
    policy.value = c;
    dates.value = [c.start_on, c.end_on];
    await query();
  } catch (e) {
    fail(e);
  }
}
function configure() {
  if (!policy.value) return;
  cutoff.value = policy.value.cutoff_day;
  days.value = policy.value.notice_days;
  setting.value = true;
}
async function save() {
  if (busy.value) return;
  busy.value = true;
  try {
    const c = await saveCycle({
      ...params(),
      cutoff_day: cutoff.value,
      notice_days: days.value,
    });
    policy.value = c;
    dates.value = [c.start_on, c.end_on];
    setting.value = false;
    ElMessage.success("已更新对账周期和交期提醒");
    await query();
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
async function generate(parties: Parties) {
  if (busy.value || !checked.value.length || !date.value) return;
  busy.value = true;
  try {
    const payload = {
      ...period(),
      ...parties,
      statement_on: date.value,
      selections: [...checked.value],
      expected_total: total.value,
    };
    detail.value = await createBill(payload);
    choosing.value = false;
    await query();
  } catch (e) {
    if (e !== "cancel" && e !== "close") fail(e);
  } finally {
    busy.value = false;
  }
}
async function open(id: string) {
  try {
    detail.value = await getBill(id);
  } catch (e) {
    fail(e);
  }
}
async function change(action: "confirm" | "void") {
  if (!detail.value || busy.value) return;
  busy.value = true;
  const id = detail.value.id;
  try {
    await ElMessageBox.confirm(
      action === "confirm"
        ? "请确认供应商已核对金额。确认后本单将锁定。"
        : "作废后原明细可重新对账，是否继续？",
      action === "confirm" ? "登记供应商确认" : "作废对账单",
    );
    detail.value = await updateBill(id, action);
    await query();
  } catch (e) {
    if (e !== "cancel" && e !== "close") fail(e);
  } finally {
    busy.value = false;
  }
}
onMounted(async () => {
  try {
    options.value = await statementOptions();
    reset();
  } catch (e) {
    fail(e);
  }
});
</script>
<template>
  <div>
    <el-card shadow="never">
      <template #header><strong>供应商对账</strong></template>
      <el-form inline class="erp-query-form" @submit.prevent>
        <el-form-item v-if="(options?.orgs.length || 0) > 1"
          ><el-select v-model="org" style="width: 180px" @change="choose"
            ><el-option
              v-for="o in options?.orgs"
              :key="o.id"
              :value="o.id"
              :label="o.org_name" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-select
            v-model="supplier"
            placeholder="请选择供应商"
            clearable
            filterable
            style="width: 225px"
            @change="choose"
            ><el-option
              v-for="s in options?.suppliers"
              :key="s.id"
              :value="s.id"
              :label="s.supplier_name" /></el-select
        ></el-form-item>
        <el-form-item label="对账期限"
          ><el-date-picker
            v-model="dates"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 255px"
            @change="clear"
        /></el-form-item>
        <el-form-item v-if="tab === 'items'"
          ><el-select v-model="kind" style="width: 155px" @change="query"
            ><el-option label="采购和委外合并" value="all" /><el-option
              label="仅采购"
              value="purchase" /><el-option
              label="仅委外"
              value="outsource" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-button type="primary" @click="query">查询</el-button
          ><el-button @click="reset">重置</el-button
          ><el-button v-if="manage" :disabled="!policy" @click="configure"
            >周期与提醒设置</el-button
          ></el-form-item
        >
      </el-form>
      <el-tabs v-model="tab" @tab-change="page = 1"
        ><el-tab-pane label="待对账明细" name="items" /><el-tab-pane
          label="对账单记录"
          name="records"
      /></el-tabs>
      <div v-loading="loading">
        <template v-if="tab === 'items'">
          <div class="toolbar">
            <span
              >已选 {{ checked.length }} 笔，合计
              <strong>¥{{ total }}</strong></span
            >
            <template v-if="manage && hasPerms('pur:statement:profile')"
              ><span>对账日期</span
              ><el-date-picker
                v-model="date"
                value-format="YYYY-MM-DD"
                style="width: 155px"
              /><ActionButton
                intent="create"
                :disabled="!checked.length || !date || busy"
                @click="choosing = true"
                >生成对账单</ActionButton
              ></template
            >
            <span v-else-if="manage">生成对账单需开通对账抬头权限</span>
          </div>
          <el-table
            :data="visibleRows"
            :empty-text="
              supplier ? '本期暂无待对账明细' : '请选择供应商查看明细'
            "
          >
            <el-table-column v-if="manage" width="50"
              ><template #header
                ><el-checkbox
                  aria-label="选择本期全部来源"
                  :model-value="
                    keys.length > 0 && checked.length === keys.length
                  "
                  :indeterminate="
                    checked.length > 0 && checked.length < keys.length
                  "
                  @change="(v) => (checked = v ? [...keys] : [])" /></template
              ><template #default="{ row }"
                ><el-checkbox
                  aria-label="选择这笔业务"
                  :model-value="checked.includes(row.selection)"
                  @change="
                    (v) =>
                      (checked = v
                        ? [...checked, row.selection]
                        : checked.filter((k) => k !== row.selection))
                  " /></template
            ></el-table-column>
            <el-table-column prop="delivery_on" label="交货日期" width="115" />
            <el-table-column
              prop="delivery_no_snapshot"
              label="送货单号"
              min-width="115"
            />
            <el-table-column
              prop="order_no_snapshot"
              label="采购 / 委外单号"
              min-width="180"
            />
            <el-table-column
              prop="work_order_no_snapshot"
              label="生产单号"
              min-width="150"
            />
            <el-table-column
              prop="drawing_snapshot"
              label="图号"
              min-width="125"
            />
            <el-table-column
              prop="description_snapshot"
              label="费用说明"
              min-width="160"
            />
            <el-table-column
              prop="quantity"
              label="数量"
              align="right"
              width="90"
            />
            <el-table-column prop="unit_snapshot" label="单位" width="75" />
            <el-table-column
              prop="unit_price"
              label="单价（元）"
              align="right"
              width="105"
            />
            <el-table-column
              prop="amount"
              label="金额（元）"
              align="right"
              width="120"
            />
          </el-table>
        </template>
        <el-table
          v-else
          :data="records.slice((page - 1) * size, page * size)"
          empty-text="暂无与所选期限重叠的对账单"
        >
          <el-table-column
            prop="statement_no"
            label="对账单号"
            min-width="215"
          /><el-table-column prop="supplier" label="供应商" min-width="165" />
          <el-table-column label="对账期限" width="215"
            ><template #default="{ row }"
              >{{ row.start_on }} 至 {{ row.end_on }}</template
            ></el-table-column
          >
          <el-table-column
            prop="statement_on"
            label="对账日期"
            width="115"
          /><el-table-column
            prop="total"
            label="金额（元）"
            align="right"
            width="130"
          /><el-table-column
            prop="status"
            label="状态"
            width="130"
          /><el-table-column label="操作" width="95"
            ><template #default="{ row }"
              ><el-button link type="primary" @click="open(row.id)"
                >详情</el-button
              ></template
            ></el-table-column
          >
        </el-table>
        <ListPagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="tab === 'items' ? items.length : records.length"
        />
      </div>
    </el-card>
    <el-dialog
      v-model="setting"
      title="供应商周期与提醒设置"
      width="min(510px,95vw)"
    >
      <el-form label-width="135px"
        ><el-form-item label="每月结账日"
          ><el-input-number
            v-model="cutoff"
            :min="1"
            :max="31"
            :precision="0"
          />
          日</el-form-item
        >
        <el-form-item
          ><span
            >31 表示自然月。选 25 日时，周期为上月 26 日到本月 25
            日。查询默认取最近已结束的周期。</span
          ></el-form-item
        >
        <el-form-item label="回厂前提前提醒"
          ><el-input-number v-model="days" :min="0" :max="365" :precision="0" />
          天</el-form-item
        ></el-form
      >
      <div class="erp-form-actions">
        <el-button @click="setting = false">取消</el-button
        ><el-button type="primary" :loading="busy" @click="save"
          >保存</el-button
        >
      </div></el-dialog
    >
    <PartiesDialog
      v-if="choosing"
      :org="org"
      :supplier="supplier"
      :summary="checked.length + ' 笔，合计 ¥' + total + '，对账日期 ' + date"
      :busy="busy"
      @close="choosing = false"
      @confirm="generate"
    />
    <Sheet
      v-if="detail"
      :bill="detail"
      :manage="manage"
      :busy="busy"
      @close="detail = undefined"
      @change="change"
    />
  </div>
</template>
<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin: 12px 0 20px;
}
.toolbar strong {
  font-size: 18px;
  color: var(--el-color-primary);
  margin-right: 16px;
}
</style>
