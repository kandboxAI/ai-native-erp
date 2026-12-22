<script setup lang="ts">
import { ref, computed, onMounted, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import ListPagination from "@/components/ListPagination/index.vue";
import {
  statementOptions,
  getProgress,
  type StatementOptions,
  type Progress,
} from "@plugins/pur/web/src/api/pur";
defineOptions({ name: "PurTracking" });
const route = useRoute();
const options = ref<StatementOptions>(),
  org = ref(""),
  supplier = ref(""),
  dates = ref<string[]>([]),
  keyword = ref(String(route.query.number || "")),
  alert = ref("");
const items = ref<Progress[]>([]),
  loading = ref(false),
  page = ref(1),
  size = ref(10);
const states = {
  late: "已逾期",
  soon: "临近到期",
  normal: "未到期",
  returned: "已回厂",
};
const selected = ref("");
const filtered = computed(() =>
  items.value.filter((r) => !selected.value || r.alert === selected.value),
);
let seq = 0;
const fail = (e: unknown) =>
  ElMessage.error(getHttpErrorMessage(e, "读取交期失败"));
async function query(reset = false) {
  if (reset) {
    supplier.value = "";
    dates.value = [];
    alert.value = "";
    keyword.value = "";
    org.value = options.value?.org_id || options.value?.orgs[0]?.id || "";
  }
  if (!org.value) return;
  const id = ++seq;
  const word = keyword.value.trim().toLowerCase(),
    state = alert.value;
  loading.value = true;
  try {
    const result = await getProgress({
      org_id: org.value,
      supplier_id: supplier.value || undefined,
      start: dates.value?.[0],
      end: dates.value?.[1],
    });
    if (id !== seq) return;
    items.value = result.filter((r) =>
      [r.order_no, r.work_order_no, r.drawing, r.product]
        .join(" ")
        .toLowerCase()
        .includes(word),
    );
    selected.value = state;
    page.value = 1;
  } catch (e) {
    if (id === seq) {
      items.value = [];
      fail(e);
    }
  } finally {
    if (id === seq) loading.value = false;
  }
}
function choose(k: string) {
  selected.value = alert.value = selected.value === k ? "" : k;
  page.value = 1;
}
const time = (value?: string) =>
  value
    ? new Date(value).toLocaleString("zh-CN", {
        hour12: false,
        timeZone: "Asia/Shanghai",
      })
    : "—";
function notificationFilters() {
  const target = options.value?.orgs.find((o) => o.id === route.query.org);
  org.value =
    target?.id || options.value?.org_id || options.value?.orgs[0]?.id || "";
  keyword.value = String(route.query.number || "");
  supplier.value = "";
  dates.value = [];
  alert.value = "";
}
onMounted(async () => {
  try {
    options.value = await statementOptions();
    notificationFilters();
    await query();
  } catch (e) {
    fail(e);
  }
});
watch(
  () => route.fullPath,
  () => {
    if (route.path === "/pur/tracking" && options.value) {
      notificationFilters();
      void query();
    }
  },
);
</script>
<template>
  <div>
    <el-card shadow="never">
      <template #header><strong>交期跟踪</strong></template>
      <el-form inline class="erp-query-form" @submit.prevent>
        <el-form-item v-if="(options?.orgs.length || 0) > 1"
          ><el-select v-model="org" style="width: 175px"
            ><el-option
              v-for="o in options?.orgs"
              :key="o.id"
              :value="o.id"
              :label="o.org_name" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-select
            v-model="supplier"
            clearable
            filterable
            placeholder="全部供应商"
            style="width: 200px"
            ><el-option
              v-for="s in options?.suppliers"
              :key="s.id"
              :value="s.id"
              :label="s.supplier_name" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-input
            v-model="keyword"
            clearable
            style="width: 235px"
            placeholder="工单、图号、货品或委外单号"
            @keyup.enter="query()"
        /></el-form-item>
        <el-form-item label="预计回厂"
          ><el-date-picker
            v-model="dates"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 245px"
        /></el-form-item>
        <el-form-item
          ><el-select
            v-model="alert"
            clearable
            placeholder="全部交期"
            style="width: 130px"
            ><el-option
              v-for="(v, k) in states"
              :key="k"
              :value="k"
              :label="v" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-button type="primary" @click="query()">查询</el-button
          ><el-button @click="query(true)">重置</el-button></el-form-item
        ></el-form
      >
      <div class="counts">
        <el-button
          v-for="(v, k) in states"
          :key="k"
          :type="
            k === 'late'
              ? 'danger'
              : k === 'soon'
                ? 'warning'
                : k === 'returned'
                  ? 'success'
                  : 'primary'
          "
          :plain="selected !== k"
          @click="choose(k)"
          >{{ v }}　{{ items.filter((r) => r.alert === k).length }}</el-button
        >
      </div>
      <el-table
        v-loading="loading"
        :data="filtered.slice((page - 1) * size, page * size)"
        row-key="id"
      >
        <el-table-column prop="supplier" label="供应商" min-width="155" />
        <el-table-column label="生产单号 / 图号" min-width="160"
          ><template #default="{ row }"
            >{{ row.work_order_no }}<br />{{ row.drawing }}</template
          ></el-table-column
        >
        <el-table-column prop="operation" label="委外工序" min-width="115" />
        <el-table-column label="合格 / 计划" width="110"
          ><template #default="{ row }"
            >{{ +row.good }} / {{ +row.quantity }} {{ row.unit }}</template
          ></el-table-column
        >
        <el-table-column label="外发时间" min-width="156"
          ><template #default="{ row }">{{
            time(row.sent_at)
          }}</template></el-table-column
        >
        <el-table-column prop="expected_on" label="预计回厂" width="115" />
        <el-table-column label="实际回厂" min-width="156"
          ><template #default="{ row }">{{
            time(row.returned_at)
          }}</template></el-table-column
        >
        <el-table-column label="外发天数" width="90"
          ><template #default="{ row }">{{
            row.elapsed ?? "—"
          }}</template></el-table-column
        >
        <el-table-column prop="order_no" label="委外单号" min-width="190" />
        <el-table-column label="进度" fixed="right" width="148"
          ><template #default="{ row }"
            >{{ row.paused ? "暂停 · " : "" }}{{ row.stage }}</template
          ></el-table-column
        >
        <el-table-column label="交期" fixed="right" width="115"
          ><template #default="{ row }"
            ><el-tag
              :type="
                row.alert === 'late'
                  ? 'danger'
                  : row.alert === 'soon'
                    ? 'warning'
                    : row.alert === 'returned'
                      ? 'success'
                      : 'primary'
              "
              >{{
                row.alert === "returned"
                  ? "已回厂"
                  : row.days < 0
                    ? "逾期 " + -row.days + " 天"
                    : row.days === 0
                      ? "今日到期"
                      : "剩 " + row.days + " 天"
              }}</el-tag
            ></template
          ></el-table-column
        >
      </el-table>
      <ListPagination
        v-model:current-page="page"
        v-model:page-size="size"
        :total="filtered.length"
      />
    </el-card>
  </div>
</template>
<style scoped>
.counts {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
}
.counts .el-button {
  margin: 0;
}
</style>
