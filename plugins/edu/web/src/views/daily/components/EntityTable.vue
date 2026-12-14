<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { message } from "@/utils/message";
import {
  deleteDailyRow,
  getDailyList,
  getDailyOptions,
  saveDailyRow
} from "@plugins/edu/web/src/api/eduDailyManagement";
import type { DailySchema, DailyField } from "@plugins/edu/web/src/views/daily/schemas";
import { statusTagType } from "@plugins/edu/web/src/views/daily/schemas";
import { mergeDailyOptions } from "@plugins/edu/web/src/views/daily/options";
import AddFill from "~icons/ri/add-circle-line";
import EditPen from "~icons/ep/edit-pen";
import Delete from "~icons/ep/delete";
import Refresh from "~icons/ep/refresh";

defineOptions({ name: "DailyEntityTable" });

const props = defineProps<{
  schema: DailySchema;
  compact?: boolean;
}>();
const router = useRouter();
const route = useRoute();

const loading = ref(false);
const dataList = ref<Record<string, any>[]>([]);
const optionsMap =
  ref<Record<string, Array<{ label: string; value: string }>>>(
    mergeDailyOptions()
  );
const drawerVisible = ref(false);
const form = ref<Record<string, any>>({});
const query = reactive<Record<string, any>>({ keyword: "" });
const returnTo = computed(() => String(route.query.returnTo || ""));
const returnLabel = computed(() => String(route.query.returnLabel || "返回"));
const draftKey = computed(() => `daily-entity-draft:${props.schema.entity}`);
const pagination = reactive({
  total: 0,
  pageSize: props.compact ? 5 : 20,
  currentPage: 1,
  background: true
});

const tableFields = computed(() =>
  props.schema.fields.filter(field => !field.hideInTable)
);
const searchFields = computed(() =>
  props.schema.fields.filter(field => field.search)
);
const columns = computed<TableColumnList>(() => [
  { type: "index", label: "序号", width: 70 },
  ...tableFields.value.map(field => ({
    label: field.label,
    prop: field.prop,
    minWidth: field.minWidth || 120,
    formatter: (row: Record<string, any>) =>
      displayValue(field, row[field.prop]),
    slot: ["status", "data_scope"].includes(field.prop) ? field.prop : undefined
  })),
  { label: "操作", fixed: "right", width: 160, slot: "operation" }
]);

function fieldOptions(
  field: DailyField,
  values: Record<string, any> = form.value
) {
  const options = field.options
    ? field.options
    : field.optionsKey
      ? optionsMap.value[field.optionsKey] || []
      : [];
  if (!field.dependsOn || !values[field.dependsOn]) return options;
  const parentKey = field.optionParentKey || "parent_name";
  return options.filter(
    option =>
      String(option[parentKey] || "") === String(values[field.dependsOn])
  );
}

function displayValue(field: DailyField | undefined, value: unknown) {
  if (value === undefined || value === null || value === "") return "-";
  if (!field) return String(value);
  const option = fieldOptions(field).find(
    item => String(item.value) === String(value)
  );
  return option?.label || String(value);
}

function fieldChanged(field: DailyField) {
  props.schema.fields
    .filter(item => item.dependsOn === field.prop)
    .forEach(item => {
      const selected = form.value[item.prop];
      if (
        selected &&
        !fieldOptions(item).some(option => option.value === selected)
      ) {
        form.value[item.prop] = "";
      }
    });
}

function queryFieldChanged(field: DailyField) {
  props.schema.fields
    .filter(item => item.dependsOn === field.prop)
    .forEach(item => {
      const selected = query[item.prop];
      if (
        selected &&
        !fieldOptions(item, query).some(option => option.value === selected)
      ) {
        query[item.prop] = "";
      }
    });
}

function openManagePage(field: DailyField) {
  if (!field.managePath) return;
  sessionStorage.setItem(draftKey.value, JSON.stringify(form.value));
  const returnTarget = router.resolve({
    path: route.path,
    query: { ...route.query, restoreDraft: "1" }
  }).fullPath;
  router.push({
    path: field.managePath,
    query: {
      returnTo: returnTarget,
      returnLabel: field.manageReturnLabel || `返回${props.schema.title}`
    }
  });
}

function restoreDraft() {
  if (route.query.restoreDraft !== "1") return;
  const value = sessionStorage.getItem(draftKey.value);
  if (!value) return;
  try {
    form.value = { ...createEmptyForm(), ...JSON.parse(value) };
    drawerVisible.value = true;
  } finally {
    sessionStorage.removeItem(draftKey.value);
  }
}

function backToSource() {
  if (returnTo.value) router.push(returnTo.value);
}

async function loadOptions() {
  const { data } = await getDailyOptions();
  optionsMap.value = mergeDailyOptions(data);
}

async function loadData() {
  loading.value = true;
  try {
    const filters = Object.fromEntries(
      searchFields.value
        .filter(field => query[field.prop])
        .map(field => [field.prop, query[field.prop]])
    );
    const { data } = await getDailyList({
      entity: props.schema.entity,
      page: pagination.currentPage,
      pageSize: pagination.pageSize,
      keyword: query.keyword,
      ...filters
    });
    dataList.value = data.list;
    pagination.total = data.total;
  } finally {
    loading.value = false;
  }
}

function resetQuery() {
  Object.keys(query).forEach(key => (query[key] = ""));
  pagination.currentPage = 1;
  loadData();
}

function createEmptyForm() {
  return Object.fromEntries(
    props.schema.fields.map(field => [
      field.prop,
      field.prop === "status" ? "启用" : field.type === "number" ? 0 : ""
    ])
  );
}

function openForm(row?: Record<string, any>) {
  form.value = row ? { ...createEmptyForm(), ...row } : createEmptyForm();
  drawerVisible.value = true;
}

async function submitForm() {
  const missing = props.schema.fields.find(
    field => field.required && !form.value[field.prop]
  );
  if (missing) {
    message(`请填写${missing.label}`, { type: "warning" });
    return;
  }
  const result = await saveDailyRow({
    entity: props.schema.entity,
    ...form.value
  });
  if (!result.success) {
    message(result.message || "保存失败", { type: "warning" });
    return;
  }
  message("保存成功", { type: "success" });
  drawerVisible.value = false;
  await Promise.all([loadData(), loadOptions()]);
}

function removeRow(row: Record<string, any>) {
  ElMessageBox.confirm(
    `确认删除“${row.unit_name || row.class_name || row.display_name || row.role_name || row.name}”？`,
    "删除确认",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    }
  ).then(async () => {
    const result = await deleteDailyRow({
      entity: props.schema.entity,
      name: row.name
    });
    if (!result.success) {
      message(result.message || "删除失败", { type: "warning" });
      return;
    }
    message("已删除", { type: "success" });
    await loadData();
  });
}

watch(
  () => props.schema.entity,
  async () => {
    pagination.currentPage = 1;
    Object.keys(query).forEach(key => (query[key] = ""));
    await Promise.all([loadOptions(), loadData()]);
    restoreDraft();
  }
);

onMounted(async () => {
  await loadOptions();
  await loadData();
  restoreDraft();
});

defineExpose({ loadData });
</script>

<template>
  <section class="daily-entity list-page">
    <ReListHeading :title="schema.title" />
    <section class="list-query-panel">
      <el-form
        :inline="true"
        :model="query"
        class="search-form bg-bg_color w-full px-6 pt-3 overflow-auto list-filters"
      >
        <el-form-item label="关键字">
          <el-input
            v-model="query.keyword"
            placeholder="请输入名称、编号等"
            clearable
            class="w-45!"
            @keyup.enter="loadData"
          />
        </el-form-item>
        <el-form-item
          v-for="field in searchFields.filter((field) => field.type === 'select')"
          :key="field.prop"
          :label="field.label"
        >
          <el-select
            v-model="query[field.prop]"
            clearable
            class="w-40!"
            @change="queryFieldChanged(field)"
          >
            <el-option
              v-for="option in fieldOptions(field, query)"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button
            data-list-query="search"
            type="primary"
            :icon="useRenderIcon(Refresh)"
            @click="loadData"
          >
            查询
          </el-button>
          <el-button data-list-query="reset" @click="resetQuery">重置</el-button>
        </el-form-item>
      </el-form>

      <PureTableBar :list-heading="false" :title="schema.title" :columns="columns" @refresh="loadData">
        <template #buttons>
          <el-button data-action="neutral" v-if="returnTo" @click="backToSource">
            {{ returnLabel }}
          </el-button>
          <el-button
            data-list-action="create"
            type="primary"
            :icon="useRenderIcon(AddFill)"
            @click="openForm()"
          >
            新增
          </el-button>
        </template>
        <template v-slot="{ size, dynamicColumns }">
          <ReListTable
            list-key="EntityTable-0"
            engine="pure"
            :list-refresh="loadData"
            adaptive
            align-whole="center"
            row-key="name"
            showOverflowTooltip
            :loading="loading"
            :size="size"
            :data="dataList"
            :columns="dynamicColumns"
            :pagination="pagination"
            :paginationSmall="size === 'small'"
            :header-cell-style="{
              background: 'var(--el-fill-color-light)',
              color: 'var(--el-text-color-primary)',
            }"
            @page-size-change="
              (value: number) => {
                pagination.pageSize = value;
                loadData();
              }
            "
            @page-current-change="
              (value: number) => {
                pagination.currentPage = value;
                loadData();
              }
            "
          >
            <template #status="{ row }">
              <el-tag
                :type="
                  statusTagType(
                    displayValue(
                      schema.fields.find((item) => item.prop === 'status'),
                      row.status,
                    ),
                  )
                "
                effect="plain"
              >
                {{
                  displayValue(
                    schema.fields.find((item) => item.prop === "status"),
                    row.status,
                  )
                }}
              </el-tag>
            </template>
            <template #data_scope="{ row }">
              <el-tag type="primary" effect="plain">
                {{
                  displayValue(
                    schema.fields.find((item) => item.prop === "data_scope"),
                    row.data_scope,
                  )
                }}
              </el-tag>
            </template>
            <template #operation="{ row }">
              <el-button
                data-list-action="edit"
                link
                type="primary"
                :icon="useRenderIcon(EditPen)"
                @click="openForm(row)"
              >
                编辑
              </el-button>
              <el-button
                data-list-action="delete"
                link
                type="danger"
                :icon="useRenderIcon(Delete)"
                @click="removeRow(row)"
              >
                删除
              </el-button>
            </template>
          </ReListTable>
        </template>
      </PureTableBar>
    </section>

    <el-drawer
      v-model="drawerVisible"
      :title="form.name ? `编辑${schema.title}` : `新增${schema.title}`"
      size="500px"
    >
      <el-form label-width="110px">
        <el-form-item
          v-for="field in schema.fields.filter(
            (item) => item.prop !== 'name' || form.name,
          )"
          :key="field.prop"
          :label="field.label"
          :required="field.required"
        >
          <div v-if="field.type === 'select'" class="field-with-action">
            <el-select
              v-model="form[field.prop]"
              filterable
              clearable
              class="field-select"
              @change="fieldChanged(field)"
            >
              <el-option
                v-for="option in fieldOptions(field)"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-button
              data-action="primary"
              v-if="field.managePath"
              link
              type="primary"
              class="manage-link"
              @click="openManagePage(field)"
            >
              {{ field.manageLabel || "管理" }}
            </el-button>
          </div>
          <el-input-number
            v-else-if="field.type === 'number'"
            v-model="form[field.prop]"
            :min="0"
            class="w-full!"
          />
          <el-date-picker
            v-else-if="field.type === 'date'"
            v-model="form[field.prop]"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
          <el-input
            v-else-if="field.type === 'textarea'"
            v-model="form[field.prop]"
            type="textarea"
            :rows="4"
          />
          <el-input
            v-else
            v-model="form[field.prop]"
            :disabled="field.prop === 'name'"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="drawerVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitForm">保存</el-button>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.daily-entity {
  min-width: 0;
}

.field-with-action {
  display: flex;
  gap: 10px;
  align-items: center;
  width: 100%;
}

.field-select {
  flex: 1;
}

.manage-link {
  flex: 0 0 auto;
}
</style>
