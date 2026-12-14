<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { hasPerms } from "@/utils/auth";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { FormInstance, FormRules } from "element-plus";
import {
  exportMaterials,
  getMaterialOptions,
  listMaterialItems,
  saveMaterialItem,
  toggleMaterialItem,
  type MaterialItem,
  type MaterialOption,
  type MaterialStatus,
  type SaveMaterialPayload,
} from "@plugins/edu/web/src/api/eduAcademicMaterials";

defineOptions({ name: "EduAcademicMaterialStock" });

const loading = ref(false);
const saving = ref(false);
const exporting = ref(false);
const rows = ref<MaterialItem[]>([]);
const total = ref(0);
const dialogVisible = ref(false);
const formRef = ref<FormInstance>();
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  category: "",
  status: "",
});
/** 表单字段一律要求有值（后端可选、表单必填），避免 v-model 出现 undefined。 */
type MaterialForm = SaveMaterialPayload & {
  publisher: string;
  edition: string;
  pub_year: number | null;
  cohort: string;
  major_id: string;
};
const emptyForm = (): MaterialForm => ({
  id: undefined,
  code: "",
  name: "",
  category: "教材",
  specification: "",
  identifier: "",
  unit: "本",
  location: "",
  status: "enabled",
  publisher: "",
  edition: "",
  pub_year: null,
  cohort: "",
  major_id: "",
});
const form = reactive<MaterialForm>(emptyForm());
const rules: FormRules = {
  code: [{ required: true, message: "请输入物品编码", trigger: "blur" }],
  name: [{ required: true, message: "请输入物品名称", trigger: "blur" }],
  category: [{ required: true, message: "请选择分类", trigger: "change" }],
  unit: [{ required: true, message: "请选择计量单位", trigger: "change" }],
};
const categories = ref<MaterialOption[]>([]);
const units = ref<MaterialOption[]>([]);
const majors = ref<MaterialOption[]>([]);

async function loadOptions() {
  const result = await getMaterialOptions();
  if (result.code !== 0) return ElMessage.error(result.message);
  if (result.data.categories?.length) categories.value = result.data.categories;
  if (result.data.units?.length) units.value = result.data.units;
  majors.value = result.data.majors || [];
}

async function exportLedger() {
  exporting.value = true;
  try {
    const blob = await exportMaterials("items");
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "教材档案.csv";
    link.click();
    URL.revokeObjectURL(url);
  } finally {
    exporting.value = false;
  }
}

async function loadRows() {
  loading.value = true;
  try {
    const result = await listMaterialItems(query);
    if (result.code !== 0) return ElMessage.error(result.message);
    rows.value = result.data.items;
    total.value = result.data.total;
  } finally {
    loading.value = false;
  }
}

async function loadData() {
  await loadRows();
}

function search() {
  query.page = 1;
  loadRows();
}

function resetQuery() {
  Object.assign(query, {
    page: 1,
    keyword: "",
    category: "",
    status: "",
  });
  loadRows();
}

function openCreate() {
  Object.assign(form, emptyForm());
  dialogVisible.value = true;
}

function openEdit(row: MaterialItem | Record<string, any>) {
  Object.assign(form, {
    id: row.id,
    code: row.code,
    name: row.name,
    category: row.category,
    specification: row.specification,
    identifier: row.identifier,
    unit: row.unit,
    location: row.location,
    status: row.status,
    publisher: row.publisher || "",
    edition: row.edition || "",
    pub_year: row.pub_year ?? null,
    cohort: row.cohort || "",
    major_id: row.major_id || "",
  });
  dialogVisible.value = true;
}

async function submitForm() {
  const valid = await formRef.value?.validate().catch(() => false);
  if (!valid) return;
  saving.value = true;
  try {
    const result = await saveMaterialItem({ ...form });
    if (result.code !== 0) return ElMessage.error(result.message);
    ElMessage.success(result.message);
    dialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function changeStatus(row: MaterialItem | Record<string, any>) {
  const status: MaterialStatus =
    row.status === "enabled" ? "disabled" : "enabled";
  const verb = status === "enabled" ? "启用" : "停用";
  await ElMessageBox.confirm(`确定${verb}“${row.name}”吗？`, `${verb}物品`, {
    confirmButtonClass:
      row.status === "enabled" ? "app-button-warning" : "app-button-success",
    type: "warning",
  });
  const result = await toggleMaterialItem({ id: row.id, status });
  if (result.code !== 0) return ElMessage.error(result.message);
  ElMessage.success(result.message);
  await loadData();
}

onMounted(() => Promise.all([loadOptions(), loadData()]));
</script>

<template>
  <ReListPresentation>
    <div class="material-page list-page list-presentation-container">
      <section class="material-card list-section">
        <ReListHeading title="教材档案" data-list-key="index-0" />
        <el-alert
          title="教材入库、库存查询、安全库存设置及申领发放，统一在物资资产对应入口办理。"
          type="info"
          :closable="false"
        />
        <section class="list-query-panel">
          <el-form class="erp-query-form" inline @submit.prevent="search">
            <el-form-item label="搜索">
              <el-input
                v-model="query.keyword"
                clearable
                placeholder="请输入编码/名称/ISBN"
                @keyup.enter="search"
              />
            </el-form-item>
            <el-form-item label="分类">
              <el-select
                v-model="query.category"
                clearable
                placeholder="请选择物品分类"
              >
                <el-option
                  v-for="category in categories"
                  :key="category.value"
                  :label="category.label"
                  :value="category.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="状态">
              <el-select
                v-model="query.status"
                clearable
                placeholder="请选择使用状态"
              >
                <el-option label="启用" value="enabled" />
                <el-option label="停用" value="disabled" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button data-list-query="search" type="primary" @click="search"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetQuery"
                >重置</el-button
              >
            </el-form-item>
          </el-form>

          <ReListTable
            :list-heading="false"
            list-key="index-0"
            :list-refresh="loadRows"
            v-loading="loading"
            :data="rows"
            stripe
          >
            <el-table-column prop="code" label="物品编码" width="130" />
            <el-table-column prop="name" label="物品名称" min-width="210">
              <template #default="{ row }">
                <div class="material-name">{{ row.name }}</div>
                <div class="material-secondary">
                  {{ row.specification || "—" }}
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="category" label="分类" width="100" />
            <el-table-column
              prop="identifier"
              label="ISBN/物品条码"
              width="150"
            >
              <template #default="{ row }">{{
                row.identifier || "—"
              }}</template>
            </el-table-column>
            <el-table-column
              prop="unit"
              label="单位"
              width="70"
              align="center"
            />
            <el-table-column prop="location" label="存放位置" width="110" />
            <el-table-column
              prop="status"
              label="使用状态"
              width="90"
              align="center"
            >
              <template #default="{ row }">
                <el-tag
                  :type="row.status === 'enabled' ? 'success' : 'info'"
                  effect="plain"
                >
                  {{ row.status === "enabled" ? "启用" : "停用" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column
              v-if="hasPerms('education:materials:manage')"
              label="操作"
              width="180"
              fixed="right"
            >
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  @click="openEdit(row)"
                  >编辑</el-button
                >
                <el-button
                  :data-action="
                    row.status === 'enabled' ? 'warning' : 'success'
                  "
                  link
                  @click="changeStatus(row)"
                >
                  {{ row.status === "enabled" ? "停用" : "启用" }}
                </el-button>
              </template>
            </el-table-column>

            <template #list-actions>
              <ActionButton
                v-if="hasPerms('education:materials:export')"
                intent="download"
                :loading="exporting"
                @click="exportLedger"
                >导出档案</ActionButton
              >
              <ActionButton
                v-if="hasPerms('education:materials:manage')"
                intent="create"
                @click="openCreate"
                >新增教材</ActionButton
              >
            </template>
            <template #list-pagination>
              <ListPagination
                v-model:current-page="query.page"
                v-model:page-size="query.page_size"
                :total="total"
                :disabled="loading"
                @current-change="loadRows"
                @size-change="search"
              />
            </template>
          </ReListTable>
        </section>
      </section>

      <el-dialog
        v-model="dialogVisible"
        :title="form.id ? '编辑物品' : '新增物品'"
        width="620px"
        destroy-on-close
      >
        <el-alert
          title="此处维护教材档案，安全库存按仓库在统一安全库存设置中维护。"
          type="info"
          :closable="false"
          class="mb-4"
        />
        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-width="110px"
          class="material-dialog-form"
        >
          <el-form-item label="物品编码" prop="code">
            <el-input v-model="form.code" maxlength="30" />
          </el-form-item>
          <el-form-item label="物品名称" prop="name">
            <el-input v-model="form.name" maxlength="80" />
          </el-form-item>
          <el-form-item label="分类" prop="category">
            <el-select v-model="form.category">
              <el-option
                v-for="category in categories"
                :key="category.value"
                :label="category.label"
                :value="category.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="规格/版本" prop="specification">
            <el-input v-model="form.specification" maxlength="100" />
          </el-form-item>
          <el-form-item label="ISBN/物品条码" prop="identifier">
            <el-input v-model="form.identifier" maxlength="32" />
          </el-form-item>
          <el-form-item label="出版社" prop="publisher">
            <el-input v-model="form.publisher" maxlength="128" />
          </el-form-item>
          <el-form-item label="版次" prop="edition">
            <el-input
              v-model="form.edition"
              maxlength="64"
              placeholder="例如 第4版"
            />
          </el-form-item>
          <el-form-item label="适用专业" prop="major_id">
            <el-select
              v-model="form.major_id"
              clearable
              filterable
              placeholder="不限专业"
            >
              <el-option
                v-for="major in majors"
                :key="major.value"
                :label="major.label"
                :value="major.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="适用届别" prop="cohort">
            <el-input
              v-model="form.cohort"
              maxlength="16"
              placeholder="例如 2026，留空表示不限"
            />
          </el-form-item>
          <el-form-item label="单位" prop="unit">
            <el-select v-model="form.unit" filterable>
              <el-option
                v-for="unit in units"
                :key="unit.value"
                :label="unit.label"
                :value="unit.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="存放位置" prop="location">
            <el-input v-model="form.location" maxlength="64" />
          </el-form-item>
          <el-form-item label="状态" prop="status">
            <el-radio-group v-model="form.status">
              <el-radio value="enabled">启用</el-radio>
              <el-radio value="disabled">停用</el-radio>
            </el-radio-group>
          </el-form-item>
        </el-form>
        <template #footer>
          <div class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button data-action="neutral" @click="dialogVisible = false"
                >取消</el-button
              >
              <el-button
                data-action="primary"
                type="primary"
                :loading="saving"
                @click="submitForm"
                >保存</el-button
              >
            </div>
          </div>
        </template>
      </el-dialog>
    </div>
  </ReListPresentation>
</template>

<style lang="scss">
@use "@plugins/edu/web/src/views/education/materials/styles.scss";
</style>
