<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import ListPagination from "@/components/ListPagination/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { getMaterialRequisition, listReviewMaterialRequisitions, requisitionStatusLabels, requisitionStatusText, requisitionReviewProgress, type MaterialRequisition } from "@plugins/inv/web/src/api/inventoryRequisition";
import RequisitionDetail from "./RequisitionDetail.vue";
const route = useRoute();
const props = defineProps<{ title?: string }>();
const title = computed(() => props.title || String(route.meta.title || "物资申领前置审批"));
const query = reactive({ page: 1, page_size: 20, keyword: "", status_code: "pending_review" });
const loading = ref(false);
const rows = ref<MaterialRequisition[]>([]);
const total = ref(0);
const current = ref<MaterialRequisition | null>(null);
const visible = ref(false);
let sequence = 0;
let detailSequence = 0;
async function load() {
  const version = ++sequence;
  loading.value = true;
  rows.value = [];
  try {
    const response = await listReviewMaterialRequisitions({ ...query,
      keyword: query.keyword || undefined, status_code: query.status_code || undefined,
      review_type_key: route.meta.reviewTypeKey,
    });
    if (version !== sequence) return;
    rows.value = response.data.items;
    total.value = response.data.total;
  } catch (error) {
    if (version === sequence) ElMessage.error(getHttpErrorMessage(error, "前置审批申请加载失败"));
  } finally {
    if (version === sequence) loading.value = false;
  }
}
async function open(id: string) {
  const version = ++detailSequence;
  try {
    const response = await getMaterialRequisition(id);
    if (version !== detailSequence) return;
    current.value = response.data;
    visible.value = true;
  } catch (error) {
    if (version === detailSequence) ElMessage.error(getHttpErrorMessage(error, "申请不存在或无权查看"));
  }
}
async function changed() {
  if (current.value) await open(current.value.id);
  await load();
}
function search() { query.page = 1; load(); }
function reset() { query.keyword = ""; query.status_code = "pending_review"; search(); }
watch(() => route.meta.reviewTypeKey, () => { rows.value = []; reset(); }, { immediate: true });
watch(() => route.query.id, value => {
  detailSequence++;
  visible.value = false;
  current.value = null;
  if (typeof value === "string" && value) open(value);
}, { immediate: true });
</script>

<template>
  <section class="review-panel">
    <h2>{{ title }}</h2>
    <el-form class="erp-query-form" inline @submit.prevent="search">
      <el-form-item label="搜索"><el-input v-model="query.keyword" clearable placeholder="单号、申请人或用途" /></el-form-item>
      <el-form-item label="状态"><el-select v-model="query.status_code" clearable placeholder="全部" style="width: 160px">
        <el-option v-for="(label, value) in requisitionStatusLabels" :key="value" :value="value" :label="label" />
      </el-select></el-form-item>
      <el-form-item><el-button type="primary" native-type="submit" :disabled="loading">查询</el-button><el-button :disabled="loading" @click="reset">重置</el-button></el-form-item>
    </el-form>
    <section class="erp-list-panel">
      <el-table v-loading="loading" :data="rows">
        <el-table-column prop="request_no" label="申请单号" min-width="190" />
        <el-table-column prop="applicant_name_snapshot" label="申请人" min-width="100" />
        <el-table-column prop="warehouse_name" label="仓库" min-width="120" />
        <el-table-column prop="review_label_snapshot" label="前置审批环节" min-width="180"><template #default="{ row }">{{ requisitionReviewProgress(row) || row.review_label_snapshot }}</template></el-table-column>
        <el-table-column prop="purpose" label="用途" min-width="180" show-overflow-tooltip />
        <el-table-column label="状态" min-width="180"><template #default="{ row }">{{ requisitionStatusText(row) }}</template></el-table-column>
        <el-table-column label="操作" width="100"><template #default="{ row }"><el-button link type="primary" @click="open(row.id)">{{ row.status_code === 'pending_review' ? '办理审批' : '查看记录' }}</el-button></template></el-table-column>
      </el-table>
      <ListPagination v-model:current-page="query.page" v-model:page-size="query.page_size" :total="total" :disabled="loading" @current-change="load" @size-change="search" />
    </section>
    <el-dialog v-model="visible" title="物资申领详情" width="min(1000px, 96vw)" destroy-on-close>
      <RequisitionDetail v-if="current" :request="current" @changed="changed" />
    </el-dialog>
  </section>
</template>
<style scoped>.review-panel { padding: 20px; background: var(--el-bg-color); border-radius: 8px; }</style>
