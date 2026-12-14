<script setup lang="ts">
import { computed, reactive, ref, onMounted } from "vue";
import { ElMessageBox, type FormInstance } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import {
  ledgerOptions,
  listLedger,
  saveLedger,
  deleteLedger,
  requestId,
  type LedgerOptions,
  type LedgerRow,
  type SaveLedger
} from "@plugins/edu/web/src/api/eduHomeroomLedger";
defineOptions({ name: "StuHomeroomEvalLedger" });
const options = ref<LedgerOptions>(),
  formOptions = ref<LedgerOptions>();
const rows = ref<LedgerRow[]>([]),
  loading = ref(false),
  saving = ref(false),
  visible = ref(false),
  error = ref("");
const editing = ref<LedgerRow>(),
  formRef = ref<FormInstance>();
const query = reactive({
  month: "",
  class_id: "",
  bucket: "",
  item_key: "",
  keyword: ""
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const form = reactive<SaveLedger>({
  class_id: "",
  date: "",
  bucket: "quant",
  item_key: "",
  score: -1,
  note: "",
  request_id: ""
});
const columns: TableColumnList = [
  { prop: "date", label: "日期", width: 110 },
  { prop: "class_name", label: "班级", minWidth: 140 },
  { prop: "teacher", label: "班主任", minWidth: 100 },
  { label: "账本", slot: "bucket", width: 100 },
  { prop: "item_label", label: "项目", minWidth: 160 },
  { label: "分值", slot: "score", width: 80 },
  { prop: "note", label: "说明", minWidth: 220 },
  { prop: "recorder", label: "登记人", width: 100 },
  { label: "来源", slot: "source", width: 100 },
  { label: "操作", slot: "operation", width: 140, fixed: "right" }
];
const queryItems = computed(() =>
  query.bucket === "quant" || query.bucket === "routine"
    ? options.value?.items[query.bucket] || []
    : []
);
const formItems = computed(() => formOptions.value?.items[form.bucket] || []);
const required = (label: string) => [
  { required: true, message: `请填写${label}`, trigger: "change" }
];
const rules = computed(() => ({
  class_id: required("班级"),
  date: required("登记日期"),
  bucket: required("账本"),
  item_key: form.bucket === "quant" ? required("考核项目") : [],
  score: [
    {
      validator: (_r: unknown, v: number, done: (e?: Error) => void) =>
        done(
          !Number.isFinite(v) || v === 0 || Math.abs(v) > 1000
            ? Error("分值须为非0数字，范围为-1000至1000")
            : undefined
        ),
      trigger: "change"
    }
  ]
}));
let serial = 0;
async function refresh() {
  const ticket = ++serial;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await listLedger({
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    if (ticket === serial) {
      rows.value = data.items;
      pagination.total = data.total;
    }
  } catch (e) {
    if (ticket === serial) {
      rows.value = [];
      pagination.total = 0;
      error.value = (e as Error).message || "加载失败";
    }
  } finally {
    if (ticket === serial) loading.value = false;
  }
}
async function init() {
  try {
    options.value = (await ledgerOptions()).data;
    query.month = options.value.today.slice(0, 7);
    await refresh();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
function search() {
  pagination.currentPage = 1;
  void refresh();
}
function reset() {
  Object.assign(query, {
    month: options.value?.today.slice(0, 7) || "",
    class_id: "",
    bucket: "",
    item_key: "",
    keyword: ""
  });
  search();
}
async function open(row?: LedgerRow) {
  if (saving.value) return;
  try {
    formOptions.value = (await ledgerOptions(row ? "update" : "create")).data;
    editing.value = row;
    Object.assign(form, {
      class_id: row?.class_id || "",
      date: row?.date || formOptions.value.today,
      bucket: row?.bucket || "quant",
      item_key: row?.item_key || "",
      score: row?.score ?? -1,
      note: row?.note || "",
      request_id: row?.request_id || requestId(),
      expected_version: row?.version
    });
    visible.value = true;
  } catch (e) {
    message((e as Error).message, { type: "error" });
  }
}
async function submit() {
  if (saving.value || !(await formRef.value?.validate().catch(() => false)))
    return;
  saving.value = true;
  try {
    await saveLedger({ ...form }, editing.value?.id);
    visible.value = false;
    message("督察记录已保存", { type: "success" });
    await refresh();
  } catch (e) {
    message((e as Error).message || "保存失败，草稿已保留", { type: "error" });
  } finally {
    saving.value = false;
  }
}
async function remove(row: LedgerRow) {
  try {
    await ElMessageBox.confirm("确认删除这条督察记录？", "删除确认", {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    });
    await deleteLedger(row);
    if (rows.value.length === 1 && pagination.currentPage > 1)
      pagination.currentPage--;
    await refresh();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      message((e as Error).message, { type: "error" });
  }
}
onMounted(init);
</script>
<template>
  <ReListPresentation>
  <div class="ledger-page list-page list-presentation-container">
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      show-icon
      :closable="false"
      ><el-button data-action="primary" link @click="init">重新加载</el-button></el-alert
    >
    <PureTableBar
      title="督察记录"
      :columns="columns"
      table-key="student-homeroom-ledger"
      @refresh="refresh"
    >
      <template #buttons
        ><el-button
          data-list-action="create"
          v-if="hasPerms('homeroom_ledger:create')"
          type="primary"
          @click="open()"
          >新增</el-button
        ></template
      >
      <template v-slot="{ size, dynamicColumns }">
        <el-form :inline="true" :model="query" class="search-form list-filters">
          <el-form-item label="月份"
            ><el-date-picker
              v-model="query.month"
              type="month"
              value-format="YYYY-MM"
              clearable
              style="width: 150px"
          /></el-form-item>
          <el-form-item label="班级"
            ><el-select v-model="query.class_id" clearable style="width: 160px"
              ><el-option
                v-for="c in options?.classes"
                :key="c.value"
                :label="c.label"
                :value="c.value" /></el-select
          ></el-form-item>
          <el-form-item label="账本"
            ><el-select
              v-model="query.bucket"
              clearable
              style="width: 140px"
              @change="query.item_key = ''"
              ><el-option
                v-for="b in options?.buckets"
                :key="b.value"
                :label="b.label"
                :value="b.value" /></el-select
          ></el-form-item>
          <el-form-item label="项目"
            ><el-select
              v-model="query.item_key"
              clearable
              :disabled="!query.bucket"
              style="width: 180px"
              ><el-option
                v-for="i in queryItems"
                :key="i.key"
                :label="i.label"
                :value="i.key" /></el-select
          ></el-form-item>
          <el-form-item label="关键字"
            ><el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入班级 / 班主任 / 说明"
              style="width: 190px"
              @keyup.enter="search"
          /></el-form-item>
          <el-form-item
            ><el-button data-list-query="search" type="primary" @click="search"
              >查询</el-button
            ><el-button data-list-query="reset" @click="reset"
              >重置</el-button
            ></el-form-item
          >
        </el-form>
        <p class="hint">
          加扣分统一登记，依据填写在说明中。班主任按登记日期的任职关系自动记录。
        </p>
        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="refresh"
          row-key="id"
          stripe
          adaptive
          align-whole="center"
          showOverflowTooltip
          :loading="loading"
          :data="rows"
          :columns="dynamicColumns"
          :size="size"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)',
          }"
          @page-size-change="
            (v) => {
              pagination.pageSize = v;
              search();
            }
          "
          @page-current-change="
            (v) => {
              pagination.currentPage = v;
              refresh();
            }
          "
        >
          <template #bucket="{ row }">{{
            row.bucket === "quant" ? "班级量化" : "常规工作"
          }}</template
          ><template #score="{ row }"
            ><span :class="row.score < 0 ? 'minus' : 'plus'"
              >{{ row.score > 0 ? "+" : "" }}{{ row.score }}</span
            ></template
          ><template #source="{ row }">{{
            row.source === "mobile" ? "手机登记" : "PC登记"
          }}</template>
          <template #operation="{ row }"
            ><el-button
              data-list-action="edit"
              v-if="hasPerms('homeroom_ledger:update')"
              link
              type="primary"
              @click="open(row)"
              >编辑</el-button
            ><el-button
              data-list-action="delete"
              v-if="hasPerms('homeroom_ledger:delete')"
              link
              type="danger"
              @click="remove(row)"
              >删除</el-button
            ></template
          >
        </ReListTable>
      </template>
    </PureTableBar>
    <el-dialog
      v-model="visible"
      :title="editing ? '编辑督察记录' : '新增督察记录'"
      width="540px"
      :close-on-click-modal="false"
      :before-close="
        (done) => {
          if (!saving) done();
        }
      "
      destroy-on-close
    >
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="96px"
        :disabled="saving"
      >
        <el-form-item label="登记日期" prop="date"
          ><el-date-picker
            v-model="form.date"
            value-format="YYYY-MM-DD"
            style="width: 100%"
        /></el-form-item>
        <el-form-item label="班级" prop="class_id"
          ><el-select v-model="form.class_id" class="w-full" filterable
            ><el-option
              v-for="c in formOptions?.classes"
              :key="c.value"
              :label="c.label"
              :value="c.value" /></el-select
        ></el-form-item>
        <el-form-item label="账本" prop="bucket"
          ><el-select
            v-model="form.bucket"
            class="w-full"
            @change="form.item_key = ''"
            ><el-option
              v-for="b in formOptions?.buckets"
              :key="b.value"
              :label="b.label"
              :value="b.value" /></el-select
        ></el-form-item>
        <el-form-item label="项目" prop="item_key"
          ><el-select
            v-model="form.item_key"
            class="w-full"
            :clearable="form.bucket === 'routine'"
            :placeholder="
              form.bucket === 'routine'
                ? '可不分项，直接记入常规工作'
                : '请选择项目'
            "
            ><el-option
              v-for="i in formItems"
              :key="i.key"
              :label="i.label"
              :value="i.key" /></el-select
        ></el-form-item>
        <el-form-item label="分值" prop="score"
          ><el-input-number
            v-model="form.score"
            :min="-1000"
            :max="1000"
            :precision="2"
            :step="0.5"
            class="w-full"
        /></el-form-item>
        <el-form-item label="说明"
          ><el-input
            v-model="form.note"
            type="textarea"
            :rows="4"
            :maxlength="5000"
            show-word-limit
            placeholder="填写加扣分依据（选填）"
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" :disabled="saving" @click="visible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="submit"
          >保存</el-button
        ></template
      >
    </el-dialog>
  </div>

  </ReListPresentation>
</template>
<style scoped>
.ledger-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.hint {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.minus {
  color: var(--el-color-danger);
}

.plus {
  color: var(--el-color-success);
}
</style>
