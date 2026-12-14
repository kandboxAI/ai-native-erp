<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  createDish,
  deleteDish,
  getCanteenOptions,
  getDishes,
  syncRecipeDishes,
  updateDish,
  type CanteenOption,
  type Dish
} from "@plugins/edu/web/src/api/eduCanteen";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";

defineOptions({ name: "LogisticsCanteenDishes" });
const loading = ref(false);
const syncing = ref(false);
const canManageDishes = hasPerms("canteen:dish:manage");
const rows = ref<Dish[]>([]);
const total = ref(0);
const categories = ref<any[]>([]);
const organizations = ref<CanteenOption[]>([]);
const query = reactive({
  page: 1,
  page_size: 20,
  org_id: "",
  keyword: "",
  category_code: "",
  is_active: undefined as boolean | undefined
});
const visible = ref(false);
const saving = ref(false);
const editingId = ref("");
const form = reactive({
  org_id: "",
  dish_no: "",
  dish_name: "",
  category_code: "other",
  description: "",
  is_active: true
});

function defaultOrganizationId(items: CanteenOption[]): string {
  if (items.length === 1) return items[0].value;
  return "";
}

async function load() {
  loading.value = true;
  try {
    const { data } = await getDishes(
      Object.fromEntries(
        Object.entries(query).filter(([, v]) => v !== "" && v !== undefined)
      )
    );
    rows.value = data.list;
    total.value = data.total;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    loading.value = false;
  }
}
async function syncFromRecipes(showSuccess = true) {
  if (!canManageDishes) return;
  if (!query.org_id) {
    if (showSuccess) ElMessage.warning("请先选择需要同步菜品的供餐学校");
    return;
  }
  syncing.value = true;
  try {
    const { data } = await syncRecipeDishes(query.org_id);
    if (showSuccess) {
      ElMessage.success(
        `同步完成：新增 ${data.created_count} 道，更新 ${data.updated_count} 道`
      );
    }
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    syncing.value = false;
  }
}
async function syncAndLoad() {
  await syncFromRecipes();
  await load();
}
function openCreate() {
  editingId.value = "";
  Object.assign(form, {
    org_id: query.org_id,
    dish_no: "",
    dish_name: "",
    category_code: "other",
    description: "",
    is_active: true
  });
  visible.value = true;
}
function openEdit(row: any) {
  editingId.value = row.id;
  Object.assign(form, {
    org_id: row.org_id,
    dish_no: row.dish_no,
    dish_name: row.dish_name,
    category_code: row.category_code,
    description: row.description || "",
    is_active: row.is_active
  });
  visible.value = true;
}
async function save() {
  if (!form.org_id || !form.dish_no.trim() || !form.dish_name.trim())
    return ElMessage.warning("请选择供餐学校并填写菜品编码和名称");
  saving.value = true;
  try {
    editingId.value
      ? await updateDish(editingId.value, form)
      : await createDish(form);
    ElMessage.success("保存成功");
    visible.value = false;
    await load();
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    saving.value = false;
  }
}
async function remove(row: any) {
  try {
    await ElMessageBox.confirm(
      `确定停用并删除菜品“${row.dish_name}”？`,
      "删除确认",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      }
    );
    await deleteDish(row.id);
    ElMessage.success("删除成功");
    await load();
  } catch (e: any) {
    if (e !== "cancel") ElMessage.error(getHttpErrorMessage(e));
  }
}
onMounted(async () => {
  try {
    const data = (await getCanteenOptions()).data;
    categories.value = data.categories;
    organizations.value = data.organizations;
    query.org_id = defaultOrganizationId(organizations.value);
  } catch {}
  if (query.org_id) await syncFromRecipes(false);
  await load();
});
</script>

<template>
  <ReListPresentation>
  <div class="canteen-page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="dishes-v2">
        <template #title>菜品档案</template>
      </ReListHeading>
      <section class="list-query-panel">
        <el-form inline class="filters list-filters" @submit.prevent="load">
          <el-form-item label="供餐学校">
            <el-select
              v-model="query.org_id"
              clearable
              filterable
              placeholder="请选择学校"
              style="width: 220px"
              @change="load"
            >
              <el-option
                v-for="item in organizations"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="关键词"
            ><el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入编码或名称"
              @keyup.enter="load"
          /></el-form-item>
          <el-form-item label="分类"
            ><el-select
              v-model="query.category_code"
              clearable
              style="width: 140px"
              ><el-option
                v-for="item in categories"
                :key="item.value"
                :label="item.label"
                :value="item.value" /></el-select
          ></el-form-item>
          <el-form-item label="状态"
            ><el-select v-model="query.is_active" clearable style="width: 120px"
              ><el-option label="启用" :value="true" /><el-option
                label="停用"
                :value="false" /></el-select
          ></el-form-item>
          <el-form-item
            ><el-button data-list-query="search" type="primary" @click="load"
              >查询</el-button
            ><el-button
              data-list-query="reset"
              @click="
                Object.assign(query, {
                  org_id: '',
                  keyword: '',
                  category_code: '',
                  is_active: undefined,
                  page: 1,
                });
                load();
              "
              >重置</el-button
            ></el-form-item
          >
        </el-form>
        <ReListTable
          :list-heading="false"
          list-key="dishes-v2"
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          stripe
        >
          <el-table-column prop="dish_name" label="菜品信息" min-width="230" fixed="left">
            <template #default="{ row }"><ReListIdentity :primary="row.dish_name" :secondary="row.dish_no" /></template>
          </el-table-column>
          <el-table-column
            prop="dish_no"
            :list-hidden="true"
            label="菜品编码"
            width="240"
            show-overflow-tooltip
          />
          <el-table-column
            prop="category_label"
            label="分类"
            width="110"
          /><el-table-column prop="source_label" label="来源" width="115">
            <template #default="{ row }">
              <el-tag :type="row.recipe_id ? 'primary' : 'info'" effect="plain">{{
                row.source_label
              }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column
            prop="description"
            label="说明"
            min-width="280"
            show-overflow-tooltip
          />
          <el-table-column prop="is_active" label="状态" width="90"
            ><template #default="{ row }"
              ><el-tag :type="row.is_active ? 'success' : 'info'">{{
                row.is_active ? "启用" : "停用"
              }}</el-tag></template
            ></el-table-column
          >
          <el-table-column
            v-if="canManageDishes"
            label="操作"
            width="150"
            fixed="right"
          >
            <template #default="{ row }">
              <template v-if="!row.recipe_id">
                <el-button
                  data-list-action="edit"
                  link
                  type="primary"
                  @click="openEdit(row)"
                  >编辑</el-button
                ><el-button
                  data-list-action="delete"
                  link
                  type="danger"
                  @click="remove(row)"
                  >删除</el-button
                >
              </template>
              <span v-else class="source-tip">请在菜谱中维护</span>
            </template>
          </el-table-column>

          <template #list-actions
            ><div class="header-actions">
              <el-button
                data-action="primary"
                v-if="canManageDishes"
                :loading="syncing"
                :disabled="!query.org_id"
                @click="syncAndLoad"
                >同步菜谱</el-button
              >
              <el-button
                data-list-action="create"
                v-if="canManageDishes"
                type="primary"
                @click="openCreate"
                >新增菜品</el-button
              >
            </div></template
          >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              class="pagination"
              :total="total"
              @change="load"
          /></template>
        </ReListTable>
      </section>
    </section>
    <el-dialog
      v-model="visible"
      :title="editingId ? '编辑菜品' : '新增菜品'"
      width="520px"
      destroy-on-close
    >
      <el-form label-width="90px"
        ><el-form-item label="供餐学校" required>
          <el-select
            v-model="form.org_id"
            :disabled="Boolean(editingId)"
            filterable
            placeholder="请选择学校"
            style="width: 100%"
          >
            <el-option
              v-for="item in organizations"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="菜品编码" required
          ><el-input v-model="form.dish_no" maxlength="64" /></el-form-item
        ><el-form-item label="菜品名称" required
          ><el-input v-model="form.dish_name" maxlength="128"
        /></el-form-item>
        <el-form-item label="菜品分类"
          ><el-select v-model="form.category_code" style="width: 100%"
            ><el-option
              v-for="item in categories"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="说明"
          ><el-input
            v-model="form.description"
            type="textarea"
            :rows="3"
            maxlength="1000"
            show-word-limit /></el-form-item
        ><el-form-item label="启用"
          ><el-switch v-model="form.is_active" /></el-form-item
      ></el-form>
      <template #footer
        ><el-button data-action="neutral" @click="visible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="save"
          >保存</el-button
        ></template
      >
    </el-dialog>
  </div>
  </ReListPresentation>
</template>

<style scoped>
.canteen-page {
  padding: 4px;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.header h2 {
  margin: 0 0 6px;
  font-size: 20px;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.source-tip {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.header p {
  margin: 0;
  color: var(--el-text-color-secondary);
}

.filters {
  margin-bottom: 8px;
}

.pagination {
  justify-content: flex-end;
  margin-top: 18px;
}
</style>
