<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http";
import {
  exportLeadershipMealRecords,
  getLeadershipMealRecord,
  getLeadershipMealRecords,
  type LeadershipMealFilter,
  type LeadershipMealRecord,
  type LeadershipMealType,
} from "@plugins/edu/web/src/api/eduLeadershipMeal";

defineOptions({ name: "LogisticsLeadershipMealRecords" });
const userStore = useUserStoreHook();
const canExport = computed(() =>
  userStore.permissions.includes("leadership_meal:export"),
);
const viewAll = computed(() =>
  userStore.permissions.includes("leadership_meal:view_all"),
);
const loading = ref(false);
const exporting = ref(false);
const rows = ref<LeadershipMealRecord[]>([]);
const total = ref(0);
const query = reactive({
  page: 1,
  page_size: 20,
  date_range: null as [string, string] | null,
  meal_type_code: "" as LeadershipMealType | "",
  keyword: "",
});
// 列表与导出使用最后一次执行查询的条件，避免编辑筛选项后导出范围悄然变化。
const appliedFilters = ref<LeadershipMealFilter>({});
const detailVisible = ref(false);
const detailLoading = ref(false);
const current = ref<LeadershipMealRecord | null>(null);
const photoUrls = computed(() =>
  (current.value?.photos || []).map((photo) => photo.url).filter(Boolean),
);
let detailRequest = 0;

async function load() {
  if (loading.value) return;
  loading.value = true;
  try {
    const { data } = await getLeadershipMealRecords({
      ...appliedFilters.value,
      page: query.page,
      page_size: query.page_size,
    });
    rows.value = data.items;
    total.value = data.total;
  } catch (error) {
    rows.value = [];
    total.value = 0;
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    loading.value = false;
  }
}

function search() {
  if (loading.value) return;
  query.page = 1;
  appliedFilters.value = {
    date_from: query.date_range?.[0],
    date_to: query.date_range?.[1],
    meal_type_code: query.meal_type_code || undefined,
    keyword: query.keyword.trim() || undefined,
  };
  return load();
}

function reset() {
  query.date_range = null;
  query.meal_type_code = "";
  query.keyword = "";
  return search();
}

function resizePage() {
  query.page = 1;
  return load();
}

async function openDetail(id: string) {
  const request = ++detailRequest;
  current.value = null;
  detailVisible.value = true;
  detailLoading.value = true;
  try {
    const { data } = await getLeadershipMealRecord(id);
    if (request === detailRequest) current.value = data;
  } catch (error) {
    if (request === detailRequest) ElMessage.error(getHttpErrorMessage(error));
  } finally {
    if (request === detailRequest) detailLoading.value = false;
  }
}

async function exportRecords() {
  if (exporting.value || loading.value) return;
  exporting.value = true;
  try {
    const blob = await exportLeadershipMealRecords({ ...appliedFilters.value });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "领导陪餐记录.xlsx";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    // 文件请求失败时，Axios 仍将后端的中文业务错误装在 Blob 中。
    const data = (error as { response?: { data?: unknown } })?.response?.data;
    let message = getHttpErrorMessage(error);
    if (data instanceof Blob) {
      try {
        message = JSON.parse(await data.text()).message || message;
      } catch {
        // 保留统一的网络错误提示。
      }
    }
    ElMessage.error(message);
  } finally {
    exporting.value = false;
  }
}

onMounted(load);
</script>

<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <section class="list-section">
        <ReListHeading data-list-key="leadership-meal">
        </ReListHeading>
        <section class="list-query-panel">
          <el-form
            inline
            class="erp-query-form list-filters"
            @submit.prevent="search"
          >
            <el-form-item label="供餐日期">
              <el-date-picker
                v-model="query.date_range"
                type="daterange"
                value-format="YYYY-MM-DD"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
                :disabled="loading"
              />
            </el-form-item>
            <el-form-item label="餐次">
              <el-select
                v-model="query.meal_type_code"
                clearable
                placeholder="全部餐次"
                :disabled="loading"
              >
                <el-option label="午餐" value="lunch" />
                <el-option label="晚餐" value="dinner" />
              </el-select>
            </el-form-item>
            <el-form-item label="关键词">
              <el-input
                v-model="query.keyword"
                clearable
                maxlength="200"
                placeholder="人员 / 食品 / 情况 / 问题"
                :disabled="loading"
              />
            </el-form-item>
            <el-form-item class="list-query-actions">
              <el-button type="primary" native-type="submit" :loading="loading"
                >查询</el-button
              >
              <el-button :disabled="loading" @click="reset">重置</el-button>
            </el-form-item>
          </el-form>
          <div class="erp-list-panel">
            <ReListTable
              v-loading="loading"
              :list-heading="false"
              list-key="leadership-meal"
              :list-refresh="load"
              :data="rows"
              row-key="id"
              stripe
            >
              <el-table-column
                prop="service_date"
                label="供餐日期"
                min-width="120"
              />
              <el-table-column
                prop="meal_type_label"
                label="餐次"
                min-width="80"
              />
              <el-table-column
                prop="leader_names"
                label="陪餐人员"
                min-width="160"
                show-overflow-tooltip
              />
              <el-table-column
                prop="food_names_snapshot"
                label="陪餐食品"
                min-width="220"
                show-overflow-tooltip
              />
              <el-table-column
                prop="dining_summary"
                label="陪餐情况"
                min-width="220"
                show-overflow-tooltip
              />
              <el-table-column
                prop="issues"
                label="发现问题"
                min-width="180"
                show-overflow-tooltip
              />
              <el-table-column
                prop="reporter_name"
                label="填报人"
                min-width="110"
              />
              <el-table-column
                prop="submitted_at"
                label="提交时间"
                min-width="170"
              />
              <el-table-column label="操作" width="80" fixed="right">
                <template #default="{ row }">
                  <el-button
                    link
                    type="primary"
                    @click="openDetail(String(row.id))"
                    >查看</el-button
                  >
                </template>
              </el-table-column>
              <template #list-actions>
                <ActionButton
                  v-if="canExport"
                  intent="download"
                  :loading="exporting"
                  :disabled="loading"
                  @click="exportRecords"
                  >导出 Excel</ActionButton
                >
              </template>
              <template #list-pagination>
                <ListPagination
                  v-model:current-page="query.page"
                  v-model:page-size="query.page_size"
                  :total="total"
                  :disabled="loading"
                  @current-change="load"
                  @size-change="resizePage"
                />
              </template>
            </ReListTable>
          </div>
        </section>
      </section>
      <el-drawer
        v-model="detailVisible"
        title="领导陪餐记录详情"
        size="min(720px, 100vw)"
        @close="detailRequest++"
      >
        <div v-loading="detailLoading">
          <el-descriptions v-if="current" :column="1" border>
            <el-descriptions-item label="供餐日期">{{
              current.service_date
            }}</el-descriptions-item>
            <el-descriptions-item label="餐次">{{
              current.meal_type_label
            }}</el-descriptions-item>
            <el-descriptions-item label="陪餐人员">{{
              current.leader_names
            }}</el-descriptions-item>
            <el-descriptions-item label="陪餐食品"><span class="detail-text">{{ current.food_names_snapshot || "未记录" }}</span></el-descriptions-item>
            <el-descriptions-item label="陪餐情况"
              ><span class="detail-text">{{
                current.dining_summary
              }}</span></el-descriptions-item
            >
            <el-descriptions-item label="发现问题"
              ><span class="detail-text">{{
                current.issues || "—"
              }}</span></el-descriptions-item
            >
            <el-descriptions-item label="填报人">{{
              current.reporter_name
            }}</el-descriptions-item>
            <el-descriptions-item label="提交时间">{{
              current.submitted_at
            }}</el-descriptions-item>
            <el-descriptions-item label="现场照片">
              <div v-if="photoUrls.length" class="photo-list">
                <el-image
                  v-for="(url, index) in photoUrls"
                  :key="url"
                  :src="url"
                  :preview-src-list="photoUrls"
                  :initial-index="index"
                  fit="cover"
                  preview-teleported
                  class="photo"
                />
              </div>
              <span v-else>暂无照片</span>
            </el-descriptions-item>
          </el-descriptions>
        </div>
      </el-drawer>
    </div>
  </ReListPresentation>
</template>

<style scoped>
.detail-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.photo-list {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.photo {
  width: 140px;
  height: 110px;
  border-radius: 6px;
}
</style>
