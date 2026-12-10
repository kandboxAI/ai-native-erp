<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ArrowDown, List } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox, type UploadUserFile } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { discardFile, uploadSelectedFiles } from "@/api/systemFile";
import { getHttpErrorMessage } from "@/utils/http";
import { formatQuantity, normalizeDecimalInput } from "@/utils/quantity";
import RequisitionDetail from "@plugins/inv/web/src/views/inventory/components/RequisitionDetail.vue";
import {
  createMaterialRequisition,
  getMaterialRequisition,
  getMaterialRequisitionOptions,
  listAvailableMaterials,
  listMyMaterialRequisitions,
  requisitionReviewProgress,
  requisitionStatusText,
  type MaterialOption,
  type MaterialRequisition,
  type RequisitionWarehouseOption,
} from "@plugins/inv/web/src/api/inventoryRequisition";

defineOptions({ name: "LogisticsWarehouseRequisitionApply" });
const route = useRoute();
const activeTab = ref("apply");

const myRows = ref<MaterialRequisition[]>([]);
const myPage = ref(1);
const myTotal = ref(0);
const mineLoading = ref(false);
const mineError = ref("");
const detail = ref<MaterialRequisition | null>(null);
const detailVisible = ref(false);

let mineSequence = 0;
async function loadMine() {
  const sequence = ++mineSequence;
  mineLoading.value = true;
  mineError.value = "";
  try {
    const result = await listMyMaterialRequisitions({
      page: myPage.value,
      page_size: 10,
    });
    if (sequence !== mineSequence) return;
    myRows.value = result.data.items;
    myTotal.value = result.data.total;
  } catch (error) {
    if (sequence !== mineSequence) return;
    myRows.value = [];
    mineError.value = getHttpErrorMessage(error, "我的申请加载失败");
  } finally {
    if (sequence === mineSequence) mineLoading.value = false;
  }
}

let detailSequence = 0;
async function openMine(id: string, errorMessage = "详情加载失败") {
  const sequence = ++detailSequence;
  try {
    const result = await getMaterialRequisition(id);
    if (sequence !== detailSequence) return;
    detail.value = result.data;
    detailVisible.value = true;
  } catch (error) {
    if (sequence === detailSequence) {
      ElMessage.error(getHttpErrorMessage(error, errorMessage));
    }
  }
}

async function refreshMine() {
  if (detail.value) await openMine(detail.value.id);
  await loadMine();
}

watch(
  () =>
    route.name === "LogisticsWarehouseRequisitionApply"
      ? route.query.id
      : undefined,
  (id) => {
    detailSequence++;
    detailVisible.value = false;
    detail.value = null;
    if (typeof id !== "string" || !id) return;
    activeTab.value = "mine";
    void openMine(id, "申请不存在或无权查看");
  },
  { immediate: true },
);

watch(
  activeTab,
  (tab) => {
    if (tab === "mine") void loadMine();
  },
  { immediate: true },
);

const warehouseId = ref("");
const warehouses = ref<RequisitionWarehouseOption[]>([]);
const warehouseLoading = ref(false);
const warehouseError = ref("");
const changingWarehouse = ref(false);
const selectedWarehouse = computed(() =>
  warehouses.value.find((item) => item.id === warehouseId.value),
);
const approvalError = computed(
  () => selectedWarehouse.value?.requisition_approval_error || "",
);
const approvalPath = computed(() => {
  const warehouse = selectedWarehouse.value;
  return warehouse?.requisition_approval_steps?.length
    ? warehouse.requisition_approval_steps.join(" → ")
    : warehouse?.requisition_approval_label ||
        warehouse?.requisition_approval_department_name ||
        "仓库审批";
});

const loading = ref(false);
const materialError = ref("");
const keyword = ref("");
const appliedKeyword = ref("");
const materials = ref<MaterialOption[]>([]);
const selectedMaterials = ref(
  new Map<string, { item: MaterialOption; quantity: number }>(),
);
const selectedCount = computed(() => selectedMaterials.value.size);
const summaryHeading = ref<HTMLElement | null>(null);

const purpose = ref("");
const custodyLocationNote = ref("");
const photos = ref<UploadUserFile[]>([]);
const submitting = ref(false);
const submission = ref<{ message: string; requestId?: string } | null>(null);
const submitHint = computed(() => {
  if (!warehouseId.value) return "请选择申请仓库";
  if (approvalError.value) return approvalError.value;
  if (!selectedCount.value && !purpose.value.trim()) {
    return "请选择物资并填写领用用途";
  }
  if (!selectedCount.value) return "请选择至少一种物资";
  if (!purpose.value.trim()) return "请填写领用用途";
  return "";
});

function quantityOf(itemId: string) {
  return selectedMaterials.value.get(itemId)?.quantity ?? null;
}

function setQuantity(item: MaterialOption, value: number | null | undefined) {
  if (
    submitting.value ||
    changingWarehouse.value ||
    item.warehouse_id !== warehouseId.value
  ) {
    return;
  }
  const quantity = Math.min(
    Number(item.available_quantity),
    normalizeDecimalInput(value, 3) ?? 0,
  );
  if (quantity > 0) {
    selectedMaterials.value.set(item.id, { item, quantity });
    submission.value = null;
  } else {
    selectedMaterials.value.delete(item.id);
  }
}

let materialSequence = 0;
async function loadMaterials() {
  if (!warehouseId.value) return;
  const sequence = ++materialSequence;
  const warehouse_id = warehouseId.value;
  loading.value = true;
  materialError.value = "";
  try {
    const result = await listAvailableMaterials({
      keyword: appliedKeyword.value || undefined,
      warehouse_id,
    });
    if (sequence === materialSequence) materials.value = result.data.items;
  } catch (error) {
    if (sequence !== materialSequence) return;
    materials.value = [];
    materialError.value = getHttpErrorMessage(error, "可领用物资加载失败");
  } finally {
    if (sequence === materialSequence) loading.value = false;
  }
}

async function initialize() {
  warehouseLoading.value = true;
  warehouseError.value = "";
  try {
    const result = await getMaterialRequisitionOptions();
    warehouses.value = result.data.warehouses;
    warehouseId.value = warehouses.value[0]?.id || "";
  } catch (error) {
    warehouseError.value = getHttpErrorMessage(error, "申请仓库加载失败");
  } finally {
    warehouseLoading.value = false;
  }
  await loadMaterials();
}

function discardPhoto(file: UploadUserFile) {
  const id = (file.response as { id?: string } | undefined)?.id;
  if (id) void discardFile(id).catch(() => undefined);
}

async function changeWarehouse(id: string) {
  if (id === warehouseId.value || submitting.value || changingWarehouse.value) {
    return;
  }
  changingWarehouse.value = true;
  try {
    if (selectedCount.value || photos.value.length) {
      await ElMessageBox.confirm(
        "切换仓库会清空已选物资和申请照片。已填的领用用途和使用地点会保留。",
        "切换申请仓库",
        {
          type: "warning",
          confirmButtonText: "确认切换",
          cancelButtonText: "取消",
        },
      );
    }
  } catch {
    return;
  } finally {
    changingWarehouse.value = false;
  }
  photos.value.forEach(discardPhoto);
  photos.value = [];
  selectedMaterials.value.clear();
  materials.value = [];
  submission.value = null;
  warehouseId.value = id;
  keyword.value = "";
  appliedKeyword.value = "";
  await loadMaterials();
}

function searchList() {
  if (loading.value || submitting.value) return;
  appliedKeyword.value = keyword.value.trim();
  return loadMaterials();
}

function resetList() {
  keyword.value = "";
  return searchList();
}

function showSelected() {
  summaryHeading.value?.focus({ preventScroll: true });
  summaryHeading.value?.scrollIntoView({ block: "start" });
}

function viewSubmission() {
  const id = submission.value?.requestId;
  activeTab.value = "mine";
  if (id) void openMine(id);
}

async function submit() {
  if (submitting.value || changingWarehouse.value || submitHint.value) return;
  const lines = Array.from(
    selectedMaterials.value.values(),
    ({ item, quantity }) => ({
      item_id: item.id,
      warehouse_id: item.warehouse_id,
      quantity,
    }),
  );
  submitting.value = true;
  try {
    const photo_file_ids: string[] = [];
    for (const file of photos.value) {
      const [id] = await uploadSelectedFiles([file], "requisition_apply");
      file.response = { id };
      photo_file_ids.push(id);
    }
    const result = await createMaterialRequisition({
      photo_file_ids,
      warehouse_id: warehouseId.value,
      purpose: purpose.value.trim(),
      custody_location_note: custodyLocationNote.value.trim() || undefined,
      lines,
    });
    const requests = result.data.requests;
    const requestNos = requests.map((item) => item.request_no);
    const message =
      requestNos.length > 1
        ? `申请已拆分提交：${requestNos.join("、")}`
        : `申请已提交：${requestNos[0] || result.data.submission_batch_no}`;
    submission.value = {
      message,
      requestId: requests.length === 1 ? requests[0].id : undefined,
    };
    purpose.value = "";
    custodyLocationNote.value = "";
    photos.value = [];
    selectedMaterials.value.clear();
    myPage.value = 1;
    if (activeTab.value === "mine") {
      ElMessage.success(message);
      void loadMine();
    }
    await loadMaterials();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "申请提交失败"));
  } finally {
    submitting.value = false;
  }
}

onMounted(initialize);
</script>

<template>
  <ReListPresentation>
    <div class="requisition-apply-page list-page list-presentation-container">
      <ReListHeading />
      <el-tabs v-model="activeTab" class="list-tabs">
        <el-tab-pane label="新建申领" name="apply" lazy>
          <section
            v-loading="warehouseLoading"
            class="requisition-card warehouse-card"
            data-list-context
            aria-label="申领设置"
          >
            <div class="warehouse-context">
              <div class="warehouse-field">
                <span class="context-label">申请仓库</span>
                <div
                  v-if="warehouses.length"
                  class="warehouse-options"
                  role="group"
                  aria-label="申请仓库"
                >
                  <el-button
                    v-for="warehouse in warehouses"
                    :key="warehouse.id"
                    :type="warehouse.id === warehouseId ? 'primary' : 'default'"
                    :aria-pressed="warehouse.id === warehouseId"
                    :disabled="submitting || changingWarehouse"
                    @click="changeWarehouse(warehouse.id)"
                  >
                    {{ warehouse.warehouse_name }}（{{
                      warehouse.warehouse_no
                    }}）
                  </el-button>
                </div>
                <el-button
                  v-else-if="warehouseError"
                  link
                  type="primary"
                  @click="initialize"
                >
                  重新加载
                </el-button>
                <span v-else-if="!warehouseLoading"
                  >当前账号暂无可申请仓库</span
                >
              </div>
              <div
                v-if="selectedWarehouse && !approvalError"
                class="warehouse-field"
              >
                <span class="context-label">审批流程</span>
                <span>{{ approvalPath }}</span>
              </div>
            </div>
            <el-alert
              v-if="approvalError || warehouseError"
              class="warehouse-alert"
              :title="approvalError || warehouseError"
              type="error"
              :closable="false"
              show-icon
            />
          </section>

          <div class="requisition-workspace">
            <section
              class="list-query-panel materials-panel"
              aria-label="可领物资"
            >
              <div class="materials-heading">
                <h3>可领物资</h3>
                <el-button
                  class="show-selected"
                  link
                  type="primary"
                  @click="showSelected"
                >
                  查看已选（{{ selectedCount }}）
                </el-button>
              </div>
              <el-form
                class="erp-query-form list-filters"
                inline
                :disabled="!warehouseId || loading || submitting"
                @submit.prevent="searchList"
              >
                <el-form-item label="关键词">
                  <el-input
                    v-model="keyword"
                    clearable
                    placeholder="请输入名称、编码或规格"
                    @clear="searchList"
                  />
                </el-form-item>
                <el-form-item>
                  <div class="list-query-actions">
                    <el-button
                      data-list-query="search"
                      type="primary"
                      native-type="submit"
                    >
                      查询
                    </el-button>
                    <el-button data-list-query="reset" @click="resetList"
                      >重置</el-button
                    >
                  </div>
                </el-form-item>
              </el-form>
              <ReListTable
                v-loading="loading || warehouseLoading"
                :list-heading="false"
                list-key="material-requisition-v2"
                list-title="新建申领"
                list-local
                :list-refresh="loadMaterials"
                :data="materials"
                row-key="id"
                max-height="min(59vh, 660px)"
                stripe
              >
                <template #list-actions>
                  <span
                    v-if="materials.length && !loading"
                    class="list-table-tools-label"
                  >
                    显示 {{ materials.length }} 种物资
                  </span>
                </template>
                <el-table-column
                  prop="item_name"
                  label="物资信息"
                  min-width="155"
                >
                  <template #default="{ row }">
                    <ReListIdentity
                      :primary="row.item_name"
                      :secondary="row.item_no"
                    />
                  </template>
                </el-table-column>
                <el-table-column
                  prop="item_no"
                  label="物资编号"
                  min-width="132"
                  :list-hidden="true"
                />
                <el-table-column
                  prop="category_name"
                  label="分类"
                  min-width="95"
                />
                <el-table-column
                  prop="specification"
                  label="规格"
                  min-width="110"
                />
                <el-table-column
                  prop="available_quantity"
                  label="可用数量"
                  min-width="104"
                >
                  <template #default="{ row }">
                    {{ formatQuantity(row.available_quantity) }}
                    {{ row.unit_name }}
                  </template>
                </el-table-column>
                <el-table-column label="申领数量" width="150" fixed="right">
                  <template #default="{ row }">
                    <div class="quantity-field">
                      <el-input-number
                        :model-value="quantityOf(row.id)"
                        :min="0"
                        :max="Number(row.available_quantity)"
                        :controls="false"
                        :disabled="loading || submitting || changingWarehouse"
                        :aria-label="`${row.item_name}申领数量（${row.unit_name}）`"
                        placeholder="0"
                        @update:model-value="
                          (value) => setQuantity(row as MaterialOption, value)
                        "
                      />
                      <span>{{ row.unit_name }}</span>
                    </div>
                  </template>
                </el-table-column>
                <template #empty>
                  <el-empty
                    v-if="materialError"
                    :description="materialError"
                    :image-size="64"
                  >
                    <el-button @click="loadMaterials">重试</el-button>
                  </el-empty>
                  <el-empty
                    v-else-if="!loading && !warehouseLoading"
                    :description="
                      !warehouseId
                        ? '请选择申请仓库'
                        : appliedKeyword
                          ? '未找到匹配物资'
                          : '暂无可领用物资'
                    "
                    :image-size="64"
                  />
                </template>
              </ReListTable>
            </section>

            <section
              class="requisition-card summary-card"
              aria-label="本次申领"
            >
              <header class="summary-header">
                <h3 ref="summaryHeading" tabindex="-1">本次申领</h3>
                <span class="selected-count" role="status"
                  >已选 {{ selectedCount }} 种</span
                >
              </header>
              <div class="summary-selection">
                <div v-if="submission" class="submission-result" role="status">
                  <span>{{ submission.message }}</span>
                  <el-button link type="primary" @click="viewSubmission">
                    查看申请
                  </el-button>
                </div>
                <ul
                  v-if="selectedCount"
                  class="selected-materials"
                  aria-label="已选物资"
                >
                  <li
                    v-for="{ item, quantity } in selectedMaterials.values()"
                    :key="item.id"
                  >
                    <div class="selected-material-name">
                      <strong>{{ item.item_name }}</strong>
                      <span>{{ item.item_no }}</span>
                    </div>
                    <el-input-number
                      class="selected-material-quantity"
                      :model-value="quantity"
                      :min="0"
                      :max="Number(item.available_quantity)"
                      :controls="false"
                      :disabled="submitting || changingWarehouse"
                      :aria-label="`${item.item_name}已选数量（${item.unit_name}）`"
                      @update:model-value="(value) => setQuantity(item, value)"
                    />
                    <span class="selected-material-unit">{{
                      item.unit_name
                    }}</span>
                    <el-button
                      link
                      :disabled="submitting || changingWarehouse"
                      :aria-label="`移除${item.item_name}`"
                      @click="setQuantity(item, 0)"
                    >
                      移除
                    </el-button>
                  </li>
                </ul>
                <p v-else-if="!submission" class="selection-empty">
                  <el-icon aria-hidden="true"><List /></el-icon>
                  <span>在物资列表填写数量，加入本次申领。</span>
                </p>
              </div>

              <el-form
                class="summary-form"
                label-position="top"
                :disabled="submitting"
                @submit.prevent="submit"
              >
                <div class="summary-fields">
                  <el-form-item label="领用用途" required>
                    <el-input
                      v-model="purpose"
                      type="textarea"
                      :rows="3"
                      maxlength="1000"
                      show-word-limit
                      placeholder="请说明使用场景或用途"
                    />
                  </el-form-item>
                  <details class="optional-fields">
                    <summary>
                      <span>使用地点与申请照片 <small>选填</small></span>
                      <span v-if="photos.length" class="optional-count"
                        >{{ photos.length }} 张</span
                      >
                      <el-icon class="optional-chevron" aria-hidden="true"
                        ><ArrowDown
                      /></el-icon>
                    </summary>
                    <div class="optional-fields-body">
                      <el-form-item label="使用地点">
                        <el-input
                          v-model="custodyLocationNote"
                          type="textarea"
                          :rows="2"
                          maxlength="200"
                          show-word-limit
                          placeholder="例如办公室、教室，流动使用可留空"
                        />
                        <p class="field-tip custody-tip">
                          资产发放后由你个人保管，无须固定存放地点。
                        </p>
                      </el-form-item>
                      <el-form-item label="申请照片">
                        <el-upload
                          v-model:file-list="photos"
                          class="photo-upload"
                          :auto-upload="false"
                          :disabled="submitting"
                          :limit="6"
                          list-type="picture"
                          accept="image/jpeg,image/png,image/webp"
                          @exceed="ElMessage.warning('最多上传6张照片')"
                          @remove="discardPhoto"
                        >
                          <template #trigger>
                            <ActionButton
                              intent="upload"
                              :disabled="submitting"
                            >
                              选择照片
                            </ActionButton>
                          </template>
                          <template #tip>
                            <div class="field-tip photo-upload-tip">
                              最多 6 张，每张不超过 10 MB。日常耗材无需拍照。
                            </div>
                          </template>
                        </el-upload>
                      </el-form-item>
                    </div>
                  </details>
                </div>
                <footer class="erp-form-actions summary-actions">
                  <span
                    v-if="submitHint && !submitting"
                    class="erp-form-actions__secondary field-tip summary-submit-hint"
                  >
                    {{ submitHint }}
                  </span>
                  <div class="erp-form-actions__primary">
                    <el-button
                      data-action="primary"
                      type="primary"
                      size="default"
                      native-type="submit"
                      :loading="submitting"
                      :disabled="Boolean(submitHint) || changingWarehouse"
                    >
                      提交申请
                    </el-button>
                  </div>
                </footer>
              </el-form>
            </section>
          </div>
        </el-tab-pane>

        <el-tab-pane label="我的申请与签收" name="mine" lazy>
          <section class="list-query-panel" aria-label="我的申请与签收">
            <ReListTable
              v-loading="mineLoading"
              :list-heading="false"
              :list-controls="false"
              :data="myRows"
              row-key="id"
              stripe
            >
              <el-table-column
                prop="request_no"
                label="申请单号"
                min-width="190"
              />
              <el-table-column
                prop="purpose"
                label="领用用途"
                min-width="180"
                show-overflow-tooltip
              />
              <el-table-column label="状态" min-width="180">
                <template #default="{ row }">
                  {{ requisitionStatusText(row) }}
                  <div
                    v-if="requisitionReviewProgress(row)"
                    class="review-progress"
                  >
                    {{ requisitionReviewProgress(row) }}
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="120" fixed="right">
                <template #default="{ row }">
                  <el-button
                    data-action="view"
                    link
                    type="primary"
                    @click="openMine(row.id)"
                  >
                    查看 / 签收
                  </el-button>
                </template>
              </el-table-column>
              <template #empty>
                <el-empty
                  v-if="!mineLoading"
                  :description="mineError || '暂无申请记录'"
                  :image-size="72"
                >
                  <el-button v-if="mineError" @click="loadMine">重试</el-button>
                </el-empty>
              </template>
              <template #list-pagination>
                <ListPagination
                  v-model:current-page="myPage"
                  :page-size="10"
                  :total="myTotal"
                  :disabled="mineLoading"
                  layout="total, prev, pager, next"
                  @current-change="loadMine"
                />
              </template>
            </ReListTable>
          </section>
        </el-tab-pane>
      </el-tabs>

      <el-drawer
        v-model="detailVisible"
        title="我的领用详情"
        size="min(850px, 96vw)"
      >
        <RequisitionDetail
          v-if="detail"
          :request="detail"
          @changed="refreshMine"
        />
      </el-drawer>
    </div>
  </ReListPresentation>
</template>

<style scoped lang="scss">
.requisition-apply-page {
  container-type: inline-size;
}

.requisition-card {
  min-width: 0;
  padding: 16px 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.warehouse-card {
  margin-bottom: 16px;
}

.warehouse-context,
.warehouse-field,
.warehouse-options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

.warehouse-context {
  gap: 12px 32px;
}

.warehouse-field {
  gap: 8px 12px;
  min-width: 0;
}

.warehouse-options {
  gap: 8px;
  min-width: 0;

  .el-button {
    max-width: 100%;
    height: auto;
    min-height: var(--el-component-size);
    margin: 0;
    white-space: normal;
    overflow-wrap: anywhere;
  }
}

.context-label {
  flex: none;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.warehouse-alert {
  margin-top: 12px;
}

.requisition-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) clamp(360px, 32%, 510px);
  gap: 16px;
  align-items: start;
}

.materials-panel {
  margin-bottom: 0;
}

.materials-heading,
.summary-header {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;

  h3 {
    margin: 0;
    font-size: 16px;
    font-weight: 600;
    color: var(--el-text-color-primary);
  }
}

.materials-heading {
  padding: 16px 20px 0;
}

.materials-panel :deep(.list-card-toolbar-compact) {
  min-height: 0;
  padding-block: 12px !important;
}

.show-selected {
  display: none;
}

.summary-card {
  --summary-padding-inline: 20px;

  padding: 0;
}

.summary-header {
  padding: 16px var(--summary-padding-inline) 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);

  h3 {
    font-size: 18px;
    scroll-margin-top: 16px;
  }
}

.summary-selection,
.summary-fields {
  padding-inline: var(--summary-padding-inline);
}

.summary-selection {
  padding-block: 16px;
}

.selected-count {
  padding: 3px 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 999px;
}

.selection-empty,
.selected-materials {
  margin: 0;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.selection-empty {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--el-text-color-regular);

  .el-icon {
    flex: 0 0 28px;
    width: 28px;
    height: 28px;
    color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
    border-radius: 6px;
  }
}

.selected-materials {
  max-height: 15rem;
  padding: 0 12px;
  overflow-y: auto;
  list-style: none;

  li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 80px 3em auto;
    gap: 8px;
    align-items: center;
    padding-block: 10px;
  }

  li + li {
    border-top: 1px solid var(--el-border-color-lighter);
  }
}

.selected-material-name {
  display: grid;
  gap: 2px;
  min-width: 0;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;

  strong {
    font-weight: 600;
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.selected-material-quantity.el-input-number {
  width: 100%;
}

.selected-material-unit {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}

.quantity-field {
  display: flex;
  gap: 6px;
  align-items: center;

  .el-input-number {
    width: 78px;
  }

  span {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.summary-form {
  margin: 0;

  :deep(.el-form-item__label) {
    font-weight: 600;
    color: var(--el-text-color-primary);
  }
}

.optional-fields {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;

  summary {
    display: flex;
    gap: 8px;
    align-items: center;
    padding: 11px 12px;
    font-size: 13px;
    font-weight: 600;
    color: var(--el-text-color-primary);
    cursor: pointer;
    list-style: none;
    background: var(--el-fill-color-extra-light);
    border-radius: 7px;

    &::-webkit-details-marker {
      display: none;
    }

    &:focus-visible {
      outline: 2px solid var(--el-color-primary);
      outline-offset: -2px;
    }

    small {
      margin-inline-start: 4px;
      font-size: 12px;
      font-weight: 400;
      color: var(--el-text-color-secondary);
    }
  }

  &[open] summary {
    border-bottom: 1px solid var(--el-border-color-lighter);
    border-radius: 7px 7px 0 0;
  }

  &[open] .optional-chevron {
    transform: rotate(180deg);
  }
}

.optional-count {
  font-size: 12px;
  color: var(--el-color-primary);
  white-space: nowrap;
}

.optional-chevron {
  flex: none;
  margin-inline-start: auto;
  color: var(--el-text-color-secondary);
}

.optional-fields-body {
  padding: 12px;

  .el-form-item:last-child {
    margin-bottom: 0;
  }
}

.photo-upload {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 10px;
  align-items: center;
  width: 100%;

  :deep(.el-upload-list) {
    flex-basis: 100%;
    margin: 0;
  }
}

.photo-upload-tip {
  flex: 1 1 145px;
}

.custody-tip {
  margin: 6px 0 0;
}

.field-tip {
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-regular);
}

.summary-actions {
  padding: 12px var(--summary-padding-inline);
  background: var(--el-fill-color-extra-light);
  border-top: 1px solid var(--el-border-color-lighter);
  border-radius: 0 0 7px 7px;

  .el-button {
    min-width: 104px;
  }
}

.summary-submit-hint {
  flex: 1 1 135px;
}

.submission-result {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
  padding: 8px 12px;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  background: var(--el-color-success-light-9);
  border-radius: 6px;
}

.review-progress {
  margin-top: 6px;
  font-size: 12px;
  color: var(--el-color-success);
}

@container (max-width: 900px) {
  .requisition-workspace {
    grid-template-columns: minmax(0, 1fr);
  }

  .show-selected {
    display: inline-flex;
  }
}

@container (max-width: 480px) {
  .summary-card {
    --summary-padding-inline: 14px;
  }
}
</style>
