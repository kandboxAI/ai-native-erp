<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { transformI18n } from "@/plugins/i18n";
import { sortListRows } from "@/utils/listState";
import { getEduReport, exportEduReport } from "@plugins/edu/web/src/api/education";
import { PureTableBar } from "@/components/RePureTableBar";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";
import { reportMeta } from "../schemas";

defineOptions({ name: "EduReports" });

const route = useRoute();

/** 路由上声明的报表类型（`/api/auth/menus` 的 flex_form.route.meta.report）。 */
const routeType = computed(() => String(route.meta.report || ""));

/**
 * 当前显示的报表类型：默认取路由，顶部切换器可在不改路由的前提下临时切换，
 * 便于在同一个页面里查看全部 9 类报表。
 */
const type = ref(routeType.value);
watch(routeType, value => {
  type.value = value;
});

const meta = computed(() => reportMeta[type.value]);
const pageTitle = computed(
  () =>
    (type.value === routeType.value &&
      transformI18n(String(route.meta.title || ""))) ||
    meta.value?.title
);

/** 全部报表类型；`fee: true` 的走需求 88 的双闸门。 */
const reportOptions: { value: string; label: string; fee?: boolean }[] = [
  { value: "absent", label: "缺勤学生报表" },
  { value: "monthly-attendance", label: "学生月度考勤表" },
  { value: "batch-attendance", label: "批次考勤汇总" },
  { value: "course-assessment", label: "课程成绩报表" },
  { value: "final-grades", label: "最终成绩" },
  { value: "plan-status", label: "考核计划状态" },
  { value: "student-fee", label: "学生收费汇总", fee: true },
  { value: "program-fee", label: "专业收费汇总", fee: true },
  { value: "contact", label: "学生与监护人联系方式" }
];

/** 学费类报表受需求 88 的双闸门限制：`education:fee:view` + `ar_report:view` */
const canViewFee = computed(
  () => hasPerms("education:fee:view") && hasPerms("ar_report:view")
);
const canViewList = computed(() => hasPerms("education:list"));
const isFeeReport = computed(() => type.value === "student-fee" || type.value === "program-fee");
const canView = computed(() => (isFeeReport.value ? canViewFee.value : canViewList.value));

/** 切换器只列出当前账号有权查看的报表。 */
const visibleOptions = computed(() =>
  reportOptions.filter(item =>
    (["student-fee", "program-fee"].includes(routeType.value) ? item.value === routeType.value : true) &&
    (item.fee ? canViewFee.value : canViewList.value))
);

const loading = ref(true);
const exporting = ref(false);
const errorMessage = ref("");
const table = ref<{ columns: string[]; rows: any[][] }>({
  columns: [],
  rows: []
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const columns = computed<TableColumnList>(() =>
  table.value.columns.map((label, index) => ({
    label,
    prop: String(index),
    minWidth: 120,
    sortable: "custom"
  }))
);
const reportSort = ref<{ prop?: string; order?: string }>({});
const pagedRows = computed(() => {
  const start = (pagination.currentPage - 1) * pagination.pageSize;
  return sortListRows(table.value.rows, reportSort.value.prop, reportSort.value.order).slice(start, start + pagination.pageSize);
});

const canExport = computed(
  () =>
    canView.value &&
    (!isFeeReport.value || hasPerms("ar_report:export"))
);

async function load() {
  errorMessage.value = "";
  if (!type.value) {
    table.value = { columns: [], rows: [] };
    pagination.total = 0;
    loading.value = false;
    return;
  }
  if (!canView.value) {
    table.value = { columns: [], rows: [] };
    pagination.total = 0;
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    table.value = (await getEduReport(type.value)).data;
    pagination.currentPage = 1;
    pagination.total = table.value.rows.length;
  } catch (error) {
    table.value = { columns: [], rows: [] };
    pagination.total = 0;
    errorMessage.value = getHttpErrorMessage(error, "报表加载失败");
    message(errorMessage.value, { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function onExport() {
  if (!canExport.value) {
    message("无导出权限", { type: "warning" });
    return;
  }
  exporting.value = true;
  try {
    const blob = await exportEduReport(type.value);
    const data = blob instanceof Blob ? blob : (blob as any).data;
    const url = URL.createObjectURL(new Blob([data]));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${meta.value?.title || type.value}-${new Date()
      .toISOString()
      .slice(0, 10)}.xlsx`;
    link.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    message(getHttpErrorMessage(error, "导出失败"), { type: "error" });
  } finally {
    exporting.value = false;
  }
}

function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  pagination.currentPage = 1;
}

function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
}

watch(
  () => table.value.rows.length,
  total => {
    pagination.total = total;
    const maxPage = Math.max(1, Math.ceil(total / pagination.pageSize) || 1);
    if (pagination.currentPage > maxPage) pagination.currentPage = maxPage;
  }
);

watch(type, () => {
  table.value = { columns: [], rows: [] };
  pagination.total = 0;
  pagination.currentPage = 1;
  load();
});
onMounted(load);
</script>

<template>
  <ReListPresentation>
  <div class="report-page list-page list-presentation-container">
    <el-radio-group
      v-if="visibleOptions.length > 1"
      v-model="type"
      class="mb-3"
      size="default"
    >
      <el-radio-button
        v-for="item in visibleOptions"
        :key="item.value"
        :value="item.value"
      >
        {{ item.label }}
      </el-radio-button>
    </el-radio-group>

    <el-alert
      v-if="!canView"
      type="warning"
      show-icon
      :closable="false"
      title="无权查看该报表"
      description="收费类报表需要「查看学费单与欠费」与「查看应收统计报表」两项权限；其他教务报表需要教务列表权限。"
    />
    <el-skeleton v-else-if="loading && !columns.length" :rows="6" animated />
    <PureTableBar
      v-else-if="columns.length"
      :key="type"
      :title="pageTitle"
      :columns="columns"
      :table-key="type"
      @refresh="load"
    >
      <template #buttons>
        <el-button data-list-action="export"
          type="primary"
          plain
          :loading="exporting"
          :disabled="!canExport || !table.rows.length"
          @click="onExport"
          >导出{{ meta?.title || "报表" }}</el-button
        >
      </template>
      <template v-slot="{ size, dynamicColumns }">
        <ReListTable list-key="index-0" engine="pure" :list-refresh="load"
          adaptive
          stripe
          border
          align-whole="center"
          showOverflowTooltip
          :loading="loading"
          :size="size"
          :data="pagedRows"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)'
          }"
          @page-size-change="onPageSizeChange"
          @sort-change="value => { reportSort = value; pagination.currentPage = 1; }"
          @page-current-change="onPageCurrentChange"
        />
      </template>
    </PureTableBar>
    <el-empty v-else :description="errorMessage || '该报表暂无数据'" />
  </div>

  </ReListPresentation>
</template>
